from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.outbound.exceptions import ReaderError
from app.base.outbound.persistence_sqla.text_search import SEARCH_CONFIG, prefix_tsquery_text
from app.modules.organizations.core.queries.ports.organization_reader import ListMyOrganizationsQm, OrganizationQm
from app.modules.organizations.core.queries.ports.organization_search import OrganizationSearch
from app.modules.organizations.outbound.persistence_sqla.mappings.organization import organizations_table
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_membership import (
    organization_memberships_table,
)
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_search_index import (
    ORGANIZATION_NAME_WORDS,
    ORGANIZATION_SEARCH_VECTOR,
)

_organizations = organizations_table
_memberships = organization_memberships_table


class SqlaOrganizationSearch(OrganizationSearch):
    """
    Organization search on Postgres alone (docs/plans/11-search.md, Step 5; SCH.D3.OM.J1.A1 and
    SCH.D3.OM.J1.A2). The default OrganizationSearch: it needs no infrastructure beyond Postgres.

    The query is SqlaOrganizationReader.list_for_user's, the caller's "my organizations" list, with a
    match added: the same join to the caller's ACCEPTED membership, so an outsider, a pending or
    expired invitee and a platform admin in no organization find nothing, and a membership that is
    gone stops matching at once. The same columns too, member count and role included.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def search_for_user(
        self,
        user_id: UserId,
        query: SearchQuery,
        *,
        pagination: OffsetPaginationParams,
    ) -> ListMyOrganizationsQm:
        tsquery = func.to_tsquery(SEARCH_CONFIG, prefix_tsquery_text(query))
        # Counted as list_for_user counts it: accepted memberships only, in the database.
        counted = _memberships.alias("counted")
        member_count = (
            select(func.count())
            .select_from(counted)
            .where(counted.c.organization_id == _organizations.c.id)
            .where(counted.c.accepted_at.is_not(None))
            .scalar_subquery()
        )
        from_clause = _organizations.join(_memberships, _memberships.c.organization_id == _organizations.c.id)
        conditions = (
            # Only the caller's own accepted membership qualifies an organization (SCH.D3.OM.J1.A2).
            _memberships.c.user_id == user_id,
            _memberships.c.accepted_at.is_not(None),
            ORGANIZATION_SEARCH_VECTOR.op("@@")(tsquery),
        )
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
            .order_by(
                # A name match first, whatever the description holds (Decision 8), then the best
                # match, then by id, so pages never swap rows.
                ORGANIZATION_NAME_WORDS.op("@@")(tsquery).desc(),
                func.ts_rank(ORGANIZATION_SEARCH_VECTOR, tsquery).desc(),
                _organizations.c.id.asc(),
            )
            .limit(pagination.limit)
            .offset(pagination.offset)
        )
        total_stmt = select(func.count()).select_from(from_clause).where(*conditions)
        try:
            rows = list((await self._session.execute(stmt)).all())
            # An empty page carries no window count to read, so only then is the match counted
            # on its own, as SqlaOrganizationReader does.
            total = rows[0].total if rows else int(await self._session.scalar(total_stmt) or 0)
        except SQLAlchemyError as e:
            raise ReaderError from e
        return ListMyOrganizationsQm(
            organizations=[
                OrganizationQm(
                    id=row.id,
                    name=row.name,
                    description=row.description,
                    role=row.role,
                    member_count=row.member_count,
                    created_at=row.created_at,
                    # Filled by SearchMyOrganizations from images_for (docs/plans/12-file-storage.md,
                    # Decision 38).
                    images=[],
                )
                for row in rows
            ],
            total=total,
            limit=pagination.limit,
            offset=pagination.offset,
        )
