from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.core.queries.query_support.sorting import SortingOrder, SortingParams
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.modules.organizations.core.common.entities.organization import Organization
from app.modules.organizations.core.common.entities.organization_membership import (
    OrganizationMembership,
    OrganizationRole,
)
from app.modules.organizations.core.common.factories.organization_id_factory import create_organization_id
from app.modules.organizations.core.common.factories.organization_membership_id_factory import (
    create_organization_membership_id,
)
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName
from app.modules.organizations.outbound.adapters.sqla_organization_reader import SqlaOrganizationReader
from app.modules.organizations.outbound.adapters.sqla_organization_repository import SqlaOrganizationRepository
from tests.base.integration.with_infra.factories import create_user

# Deleting my account (docs/plans/user-stories/17-security-user-stories.md): "Records that only name
# me as their creator or inviter, such as an organization I created, are kept with that name
# cleared".
pytestmark = pytest.mark.story("SEC.D5.US.J1.A3")

# docs/plans/17-security.md, Step 5a: organizations.created_by_user_id and
# organization_memberships.invited_by_user_id point at users ON DELETE SET NULL, so deleting an
# account clears its name from what it created or sent, and keeps the organization and the
# invitation. The users row is deleted with raw SQL here, standing in for the account deletion
# Step 5d builds.


async def _persist_user(it_session: AsyncSession, it_user_service: UserService) -> UserId:
    user = create_user(it_user_service)
    it_session.add(user)
    await it_session.commit()
    return user.id_


async def _delete_user(it_session: AsyncSession, user_id: UserId) -> None:
    await it_session.execute(delete(users_table).where(users_table.c.id == user_id))
    await it_session.commit()
    # Forget every loaded object, so what the tests read next comes from the database.
    it_session.expunge_all()


async def _persist_organization(it_session: AsyncSession, *, created_by_user_id: UserId) -> Organization:
    organization = Organization(
        id_=create_organization_id(),
        name=OrganizationName("Avengers"),
        description=Description("The Avengers."),
        created_by_user_id=created_by_user_id,
        created_at=UtcDatetime(datetime.now(UTC)),
    )
    it_session.add(organization)
    await it_session.commit()
    return organization


async def _persist_pending_invitation(
    it_session: AsyncSession,
    *,
    organization: Organization,
    invitee: UserId,
    inviter: UserId,
) -> OrganizationMembership:
    now = datetime.now(UTC)
    membership = OrganizationMembership(
        id_=create_organization_membership_id(),
        organization_id=organization.id_,
        user_id=invitee,
        role=OrganizationRole.MEMBER,
        invited_by_user_id=inviter,
        created_at=UtcDatetime(now),
        accepted_at=None,
        expires_at=UtcDatetime(now + timedelta(days=7)),
    )
    it_session.add(membership)
    await it_session.commit()
    return membership


async def test_deleting_its_creator_keeps_the_organization_with_no_creator(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    creator = await _persist_user(it_session, it_user_service)
    organization = await _persist_organization(it_session, created_by_user_id=creator)

    await _delete_user(it_session, creator)

    found = await SqlaOrganizationRepository(it_session).get_by_id(organization.id_)
    assert found is not None
    assert found.created_by_user_id is None


async def test_deleting_its_inviter_keeps_the_invitation_with_no_inviter(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    inviter = await _persist_user(it_session, it_user_service)
    invitee = await _persist_user(it_session, it_user_service)
    organization = await _persist_organization(it_session, created_by_user_id=inviter)
    invitation = await _persist_pending_invitation(
        it_session,
        organization=organization,
        invitee=invitee,
        inviter=inviter,
    )

    await _delete_user(it_session, inviter)

    found = await SqlaOrganizationRepository(it_session).get_membership_by_id(organization.id_, invitation.id_)
    assert found is not None
    assert found.invited_by_user_id is None


async def test_the_invitee_still_sees_an_invitation_whose_inviter_was_deleted(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    inviter = await _persist_user(it_session, it_user_service)
    invitee = await _persist_user(it_session, it_user_service)
    organization = await _persist_organization(it_session, created_by_user_id=inviter)
    invitation = await _persist_pending_invitation(
        it_session,
        organization=organization,
        invitee=invitee,
        inviter=inviter,
    )

    await _delete_user(it_session, inviter)

    # Still listed, so the invitee can accept or decline it; who sent it is no longer known.
    result = await SqlaOrganizationReader(it_session).list_invitations_for_user(
        invitee,
        pagination=OffsetPaginationParams(limit=50, offset=0),
        sorting=SortingParams(field="created_at", order=SortingOrder.ASC),
    )
    assert result["total"] == 1
    [row] = result["invitations"]
    assert row["membership_id"] == invitation.id_
    assert row["invited_by_username"] is None
