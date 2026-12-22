from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.ports.account_deletion_participant import SoleOwnedItem
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.adapters.system_utc_timer import SystemUtcTimer
from app.modules.organizations.core.common.entities.organization import Organization, OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import (
    OrganizationMembership,
    OrganizationRole,
)
from app.modules.organizations.core.common.events.organization_deleted import OrganizationDeletedEvent
from app.modules.organizations.core.common.factories.organization_id_factory import create_organization_id
from app.modules.organizations.core.common.factories.organization_membership_id_factory import (
    create_organization_membership_id,
)
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName
from app.modules.organizations.outbound.adapters.sqla_account_deletion_participant import (
    SqlaAccountDeletionParticipant,
)
from app.modules.organizations.outbound.persistence_sqla.mappings.organization import organizations_table
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_membership import (
    organization_memberships_table,
)
from tests.base.integration.with_infra.factories import create_user

# Deleting my account (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A3")

# Organizations' part in deleting an account (docs/plans/17-security.md, Step 5d; Decision 79):
# the organizations the user is the last accepted, active Owner of, which their deletion would leave
# with nobody to run them, and deleting those when the user asks. "Active" is count_owners's rule
# (ORG.D3.OM.J3.A5): an Owner whose account is deactivated can't log in to run it, so doesn't count.

NOW = datetime.now(UTC)


async def _persist_user(it_session: AsyncSession, it_user_service: UserService, *, is_active: bool = True) -> UserId:
    user = create_user(it_user_service, is_active=is_active)
    it_session.add(user)
    await it_session.commit()
    return user.id_


async def _persist_organization(it_session: AsyncSession, creator: UserId, name: str, age_days: int) -> OrganizationId:
    # age_days orders the organizations: older first.
    organization = Organization(
        id_=create_organization_id(),
        name=OrganizationName(name),
        description=Description(f"The {name}."),
        created_by_user_id=creator,
        created_at=UtcDatetime(NOW - timedelta(days=age_days)),
    )
    it_session.add(organization)
    await it_session.commit()
    return organization.id_


async def _persist_membership(
    it_session: AsyncSession,
    organization_id: OrganizationId,
    user_id: UserId,
    role: OrganizationRole,
    *,
    accepted: bool = True,
) -> None:
    now = UtcDatetime(NOW)
    it_session.add(
        OrganizationMembership(
            id_=create_organization_membership_id(),
            organization_id=organization_id,
            user_id=user_id,
            role=role,
            invited_by_user_id=user_id,
            created_at=now,
            accepted_at=now if accepted else None,
            expires_at=None if accepted else UtcDatetime(NOW + timedelta(days=7)),
        )
    )
    await it_session.commit()


async def _organization_ids(it_session: AsyncSession) -> set[OrganizationId]:
    it_session.expire_all()
    return set((await it_session.scalars(select(organizations_table.c.id))).all())


async def test_lists_only_the_organizations_i_am_the_last_active_owner_of(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    me = await _persist_user(it_session, it_user_service)
    co_owner = await _persist_user(it_session, it_user_service)
    deactivated_owner = await _persist_user(it_session, it_user_service, is_active=False)
    # Mine alone: listed.
    alone = await _persist_organization(it_session, me, "Avengers", age_days=3)
    await _persist_membership(it_session, alone, me, OrganizationRole.OWNER)
    # Another Owner who is deactivated can't run it: still mine alone, listed.
    with_deactivated = await _persist_organization(it_session, me, "X-Men", age_days=2)
    await _persist_membership(it_session, with_deactivated, me, OrganizationRole.OWNER)
    await _persist_membership(it_session, with_deactivated, deactivated_owner, OrganizationRole.OWNER)
    # Another active Owner runs it after me: not listed.
    shared = await _persist_organization(it_session, me, "Defenders", age_days=1)
    await _persist_membership(it_session, shared, me, OrganizationRole.OWNER)
    await _persist_membership(it_session, shared, co_owner, OrganizationRole.OWNER)
    # Only an Admin there, and only invited as Owner elsewhere: not mine to run.
    admin_only = await _persist_organization(it_session, co_owner, "Fantastic Four", age_days=4)
    await _persist_membership(it_session, admin_only, co_owner, OrganizationRole.OWNER)
    await _persist_membership(it_session, admin_only, me, OrganizationRole.ADMIN)
    invited = await _persist_organization(it_session, co_owner, "Inhumans", age_days=5)
    await _persist_membership(it_session, invited, co_owner, OrganizationRole.OWNER)
    await _persist_membership(it_session, invited, me, OrganizationRole.OWNER, accepted=False)
    sut = SqlaAccountDeletionParticipant(it_session, SystemUtcTimer())

    items = await sut.sole_owned_items(me)

    # Oldest first, each named so a frontend can show what would be deleted.
    assert items == [
        SoleOwnedItem(kind="organization", id=alone, name="Avengers"),
        SoleOwnedItem(kind="organization", id=with_deactivated, name="X-Men"),
    ]


@pytest.mark.story("SCH.D4.SY.J1.A1")
async def test_deleting_takes_only_those_organizations_with_their_memberships(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    me = await _persist_user(it_session, it_user_service)
    co_owner = await _persist_user(it_session, it_user_service)
    member = await _persist_user(it_session, it_user_service)
    alone = await _persist_organization(it_session, me, "Avengers", age_days=2)
    await _persist_membership(it_session, alone, me, OrganizationRole.OWNER)
    await _persist_membership(it_session, alone, member, OrganizationRole.MEMBER)
    shared = await _persist_organization(it_session, me, "Defenders", age_days=1)
    await _persist_membership(it_session, shared, me, OrganizationRole.OWNER)
    await _persist_membership(it_session, shared, co_owner, OrganizationRole.OWNER)
    sut = SqlaAccountDeletionParticipant(it_session, SystemUtcTimer())

    events = await sut.delete_sole_owned_items(me)
    await it_session.commit()

    assert await _organization_ids(it_session) == {shared}
    # One event for the organization that went, none for the one that stays, so the search index
    # drops exactly that one (docs/plans/11-search.md, Step 11; SCH.D4.SY.J1.A1). The time is the
    # clock's, so it is taken from the event itself.
    assert len(events) == 1
    assert events == [OrganizationDeletedEvent(occurred_at=events[0].occurred_at, organization_id=alone)]
    # The deleted organization's member lost access with it (ON DELETE CASCADE).
    it_session.expire_all()
    remaining = (await it_session.execute(select(organization_memberships_table.c.organization_id))).scalars().all()
    assert set(remaining) == {shared}
