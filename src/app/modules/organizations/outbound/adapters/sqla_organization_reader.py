from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Select, Table, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.visibility import Visibility
from app.base.core.queries.query_support.exceptions import SortingError
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.core.queries.query_support.sorting import SortingOrder, SortingParams
from app.base.outbound.exceptions import ReaderError
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.ports.membership_export_reader import (
    MembershipExportQm,
    MembershipExportReader,
)
from app.modules.organizations.core.queries.ports.organization_reader import (
    InvitationQm,
    ListMyInvitationsQm,
    ListMyOrganizationsQm,
    ListOrganizationMembersQm,
    OrganizationMemberQm,
    OrganizationQm,
    OrganizationReader,
    StoredOrganizationImageQm,
)
from app.modules.organizations.core.queries.ports.public_organization_profile_reader import (
    PublicOrganizationProfileReader,
    StoredPublicOrganizationQm,
)
from app.modules.organizations.outbound.persistence_sqla.mappings.organization import organizations_table
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_image import (
    organization_images_table,
)
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_membership import (
    organization_memberships_table,
)

_organizations = organizations_table
_memberships = organization_memberships_table
_images = organization_images_table


def _order_by(table: Table, sorting: SortingParams) -> tuple[ColumnElement[Any], ColumnElement[Any]]:
    # Same shape as SqlaApiKeyReader.list_by_user(): sort by the requested
    # column of `table`, with its id as a stable tie-breaker so pagination
    # never shuffles rows that share a sort value.
    sorting_column = table.c.get(sorting.field)
    if sorting_column is None:
        raise SortingError("Invalid sorting field")
    id_column = table.c.id
    if sorting.order == SortingOrder.ASC:
        return sorting_column.asc(), id_column.asc()
    return sorting_column.desc(), id_column.desc()


class SqlaOrganizationReader(OrganizationReader, MembershipExportReader, PublicOrganizationProfileReader):
    # MembershipExportReader too (docs/plans/17-security.md, Decision 76): the export's read is a
    # port of its own in core/common, but the same tables, so the same adapter. The same for
    # PublicOrganizationProfileReader (docs/plans/18-public-profiles.md, Decision 12).
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _fetch_page(
        self,
        stmt: Select[Any],
        total_stmt: Select[Any],
    ) -> tuple[list[Any], int]:
        # The page's rows carry the full matching total via a
        # count(*) OVER () window column, exactly like SqlaApiKeyReader. An
        # EMPTY page carries no rows to read it from, so only then is the
        # separate COUNT query run -- same fallback as SqlaApiKeyReader.
        try:
            rows = list((await self._session.execute(stmt)).all())
            if rows:
                return rows, rows[0].total
            return rows, int(await self._session.scalar(total_stmt) or 0)
        except SQLAlchemyError as e:
            raise ReaderError from e

    async def list_for_user(
        self,
        user_id: UserId,
        *,
        pagination: OffsetPaginationParams,
        sorting: SortingParams,
    ) -> ListMyOrganizationsQm:
        # A correlated sub-select counting each organization's ACCEPTED
        # memberships -- computed in the database with COUNT, never by
        # loading every membership row. A separate alias of the memberships
        # table, because the outer query already joins it for the caller's
        # own row.
        counted = _memberships.alias("counted")
        member_count = (
            select(func.count())
            .select_from(counted)
            .where(counted.c.organization_id == _organizations.c.id)
            .where(counted.c.accepted_at.is_not(None))
            .scalar_subquery()
        )
        # Only the caller's ACCEPTED membership qualifies an organization --
        # a pending invite is listed by list_invitations_for_user instead.
        from_clause = _organizations.join(_memberships, _memberships.c.organization_id == _organizations.c.id)
        conditions = (_memberships.c.user_id == user_id, _memberships.c.accepted_at.is_not(None))
        stmt = (
            select(
                _organizations.c.id,
                _organizations.c.name,
                _organizations.c.description,
                _organizations.c.created_at,
                _memberships.c.role,
                member_count.label("member_count"),
                func.count().over().label("total"),
            )
            .select_from(from_clause)
            .where(*conditions)
            .order_by(*_order_by(_organizations, sorting))
            .limit(pagination.limit)
            .offset(pagination.offset)
        )
        total_stmt = select(func.count()).select_from(from_clause).where(*conditions)

        rows, total = await self._fetch_page(stmt, total_stmt)
        return ListMyOrganizationsQm(
            organizations=[
                OrganizationQm(
                    id=row.id,
                    name=row.name,
                    description=row.description,
                    role=row.role,
                    member_count=row.member_count,
                    created_at=row.created_at,
                    # Filled by the query use case from images_for (docs/plans/12-file-storage.md,
                    # Decision 38).
                    images=[],
                )
                for row in rows
            ],
            total=total,
            limit=pagination.limit,
            offset=pagination.offset,
        )

    async def list_members(
        self,
        organization_id: OrganizationId,
        *,
        pagination: OffsetPaginationParams,
        sorting: SortingParams,
    ) -> ListOrganizationMembersQm:
        # Joined to users ONLY for username -- email/phone are never selected.
        from_clause = _memberships.join(users_table, users_table.c.id == _memberships.c.user_id)
        condition = _memberships.c.organization_id == organization_id
        stmt = (
            select(
                _memberships.c.id,
                users_table.c.username,
                _memberships.c.role,
                _memberships.c.accepted_at,
                _memberships.c.expires_at,
                _memberships.c.created_at,
                func.count().over().label("total"),
            )
            .select_from(from_clause)
            .where(condition)
            .order_by(*_order_by(_memberships, sorting))
            .limit(pagination.limit)
            .offset(pagination.offset)
        )
        total_stmt = select(func.count()).select_from(_memberships).where(condition)
        # The organization's own member count, independent of which page is
        # being returned -- so it's the same on every page.
        member_count_stmt = (
            select(func.count())
            .select_from(_memberships)
            .where(condition)
            .where(_memberships.c.accepted_at.is_not(None))
        )

        rows, total = await self._fetch_page(stmt, total_stmt)
        try:
            member_count = int(await self._session.scalar(member_count_stmt) or 0)
        except SQLAlchemyError as e:
            raise ReaderError from e
        return ListOrganizationMembersQm(
            members=[
                OrganizationMemberQm(
                    membership_id=row.id,
                    username=row.username,
                    role=row.role,
                    accepted_at=row.accepted_at,
                    expires_at=row.expires_at,
                    created_at=row.created_at,
                )
                for row in rows
            ],
            member_count=member_count,
            total=total,
            limit=pagination.limit,
            offset=pagination.offset,
        )

    async def list_invitations_for_user(
        self,
        user_id: UserId,
        *,
        pagination: OffsetPaginationParams,
        sorting: SortingParams,
    ) -> ListMyInvitationsQm:
        # users is joined as the INVITER (via invited_by_user_id), purely for
        # their username -- the invitee is the caller themselves.
        # An outer join (docs/plans/17-security.md, Step 5a): an inviter whose account was deleted
        # leaves invited_by_user_id NULL, and the invitation must still be listed, with no username.
        inviter = users_table.alias("inviter")
        from_clause = _memberships.join(
            _organizations, _organizations.c.id == _memberships.c.organization_id
        ).outerjoin(inviter, inviter.c.id == _memberships.c.invited_by_user_id)
        # Only the caller's own, still-PENDING, UNEXPIRED rows -- an accepted
        # row is a membership (list_for_user), not an invitation, and an
        # expired one can no longer be accepted. Expiry is compared against
        # the database's own clock (now()), since the query side has no
        # UtcTimer of its own.
        conditions = (
            _memberships.c.user_id == user_id,
            _memberships.c.accepted_at.is_(None),
            _memberships.c.expires_at > func.now(),
        )
        stmt = (
            select(
                _memberships.c.id,
                _memberships.c.organization_id,
                _organizations.c.name.label("organization_name"),
                _organizations.c.description.label("organization_description"),
                _memberships.c.role,
                inviter.c.username.label("invited_by_username"),
                _memberships.c.created_at,
                _memberships.c.expires_at,
                func.count().over().label("total"),
            )
            .select_from(from_clause)
            .where(*conditions)
            .order_by(*_order_by(_memberships, sorting))
            .limit(pagination.limit)
            .offset(pagination.offset)
        )
        total_stmt = select(func.count()).select_from(_memberships).where(*conditions)

        rows, total = await self._fetch_page(stmt, total_stmt)
        return ListMyInvitationsQm(
            invitations=[
                InvitationQm(
                    membership_id=row.id,
                    organization_id=row.organization_id,
                    organization_name=row.organization_name,
                    organization_description=row.organization_description,
                    role=row.role,
                    invited_by_username=row.invited_by_username,
                    created_at=row.created_at,
                    expires_at=row.expires_at,
                )
                for row in rows
            ],
            total=total,
            limit=pagination.limit,
            offset=pagination.offset,
        )

    async def list_memberships_for_export(
        self,
        user_id: UserId,
        *,
        limit: int,
        offset: int,
    ) -> list[MembershipExportQm]:
        # The caller's data export (docs/plans/17-security.md, Step 5b-2): every row of theirs,
        # whatever its state, so no accepted/expiry filter. The inviter is outer-joined, like
        # list_invitations_for_user, so a row whose inviter was deleted (Step 5a) is still exported.
        inviter = users_table.alias("inviter")
        from_clause = _memberships.join(
            _organizations, _organizations.c.id == _memberships.c.organization_id
        ).outerjoin(inviter, inviter.c.id == _memberships.c.invited_by_user_id)
        stmt = (
            select(
                _memberships.c.id,
                _memberships.c.organization_id,
                _organizations.c.name.label("organization_name"),
                _memberships.c.role,
                inviter.c.username.label("invited_by_username"),
                _memberships.c.created_at,
                _memberships.c.accepted_at,
                _memberships.c.expires_at,
            )
            .select_from(from_clause)
            .where(_memberships.c.user_id == user_id)
            # Oldest first, with the id as a tie-breaker, so page after page never shuffles rows
            # that share a created_at.
            .order_by(_memberships.c.created_at.asc(), _memberships.c.id.asc())
            .limit(limit)
            .offset(offset)
        )
        try:
            rows = (await self._session.execute(stmt)).all()
        except SQLAlchemyError as e:
            raise ReaderError from e
        return [
            MembershipExportQm(
                membership_id=row.id,
                organization_id=row.organization_id,
                organization_name=row.organization_name,
                role=row.role,
                invited_by_username=row.invited_by_username,
                created_at=row.created_at,
                accepted_at=row.accepted_at,
                expires_at=row.expires_at,
            )
            for row in rows
        ]

    async def images_for(self, organization_ids: Sequence[UUID]) -> dict[UUID, list[StoredOrganizationImageQm]]:
        # One query for a whole page of organizations (docs/plans/12-file-storage.md, Decision 38),
        # never one per organization. An empty page asks nothing.
        if not organization_ids:
            return {}
        stmt = (
            select(_images)
            .where(_images.c.organization_id.in_(organization_ids))
            .order_by(_images.c.organization_id, _images.c.position)
        )
        try:
            rows = (await self._session.execute(stmt)).all()
        except SQLAlchemyError as e:
            raise ReaderError from e
        # Rows come in position order within each organization, so appending keeps each list's order.
        images: dict[UUID, list[StoredOrganizationImageQm]] = {}
        for row in rows:
            images.setdefault(row.organization_id, []).append(
                StoredOrganizationImageQm(
                    id=row.id,
                    storage_key=row.storage_key,
                    filename=row.filename,
                    content_type=row.content_type,
                    size_bytes=row.size_bytes,
                    sha256=row.sha256,
                    width=row.width,
                    height=row.height,
                    position=row.position,
                    created_at=row.created_at,
                )
            )
        return images

    async def get_public_profile(self, organization_id: OrganizationId) -> StoredPublicOrganizationQm | None:
        # docs/plans/18-public-profiles.md, Step 5: the row only when it is public, so a private
        # organization and a missing one both give None (PUB.D3.AT.J1.A1). Only the fields the public
        # profile shows are read (Decision 7); its images come from images_for, the same read every
        # organization answer uses.
        stmt = select(_organizations.c.id, _organizations.c.name, _organizations.c.description).where(
            _organizations.c.id == organization_id,
            _organizations.c.visibility == Visibility.PUBLIC,
        )
        try:
            row = (await self._session.execute(stmt)).one_or_none()
        except SQLAlchemyError as e:
            raise ReaderError from e
        if row is None:
            return None
        images = await self.images_for([row.id])
        return StoredPublicOrganizationQm(
            id=row.id,
            name=row.name,
            description=row.description,
            images=images.get(row.id, []),
        )
