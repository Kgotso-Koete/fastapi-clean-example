import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.core.common.value_objects.visibility import Visibility
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.core.queries.query_support.sorting import SortingOrder, SortingParams
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.modules.organizations.core.common.entities.organization import Organization, OrganizationId
from app.modules.organizations.core.common.entities.organization_image import OrganizationImage, OrganizationImageId
from app.modules.organizations.core.common.entities.organization_membership import (
    OrganizationMembership,
    OrganizationRole,
)
from app.modules.organizations.core.common.factories.organization_id_factory import create_organization_id
from app.modules.organizations.core.common.factories.organization_membership_id_factory import (
    create_organization_membership_id,
)
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName
from app.modules.organizations.core.queries.ports.organization_reader import StoredOrganizationImageQm
from app.modules.organizations.outbound.adapters.sqla_organization_reader import SqlaOrganizationReader
from app.modules.organizations.outbound.adapters.sqla_organization_repository import SqlaOrganizationRepository
from tests.base.integration.with_infra.factories import create_user

# Mirrors test_sqla_api_key_reader.py: paginated lists with a total, sorting,
# and an empty case. The reader performs NO authorization of its own -- who
# may call each query (e.g. "only a member may list members") is enforced
# one layer up, by the query use cases via CurrentOrganizationService, exactly
# like SqlaApiKeyReader leaves ownership checks to GetApiKeyUsageStats.

_DEFAULT_PAGINATION = OffsetPaginationParams(limit=50, offset=0)
_SORT_BY_CREATED_AT_ASC = SortingParams(field="created_at", order=SortingOrder.ASC)


async def _persist_user(
    it_session: AsyncSession,
    it_user_service: UserService,
    *,
    username: str | None = None,
) -> UserId:
    # An explicit username lets a test assert on it by value; otherwise a
    # random one is generated.
    user = create_user(it_user_service, raw_username=username)
    it_session.add(user)
    await it_session.commit()
    return user.id_


async def _persist_organization(
    it_session: AsyncSession,
    *,
    created_by_user_id: UserId,
    name: str = "Avengers",
    created_at: datetime | None = None,
) -> Organization:
    organization = Organization(
        id_=create_organization_id(),
        name=OrganizationName(name),
        description=Description(f"The {name}."),
        created_by_user_id=created_by_user_id,
        created_at=UtcDatetime(created_at or datetime.now(UTC)),
    )
    it_session.add(organization)
    await it_session.commit()
    return organization


async def _persist_membership(
    it_session: AsyncSession,
    *,
    organization_id: OrganizationId,
    user_id: UserId,
    invited_by_user_id: UserId,
    role: OrganizationRole = OrganizationRole.MEMBER,
    accepted: bool = True,
    created_at: datetime | None = None,
    expires_at: datetime | None = None,
) -> OrganizationMembership:
    now = UtcDatetime(created_at or datetime.now(UTC))
    # A pending invite expires 7 days after it was created unless a test says
    # otherwise (e.g. an expiry already in the past).
    pending_expiry = UtcDatetime(expires_at or now.value + timedelta(days=7))
    membership = OrganizationMembership(
        id_=create_organization_membership_id(),
        organization_id=organization_id,
        user_id=user_id,
        role=role,
        invited_by_user_id=invited_by_user_id,
        created_at=now,
        # accepted=False leaves accepted_at as None -- a still-pending invite.
        accepted_at=now if accepted else None,
        # The entity requires a pending invite to expire and an accepted
        # membership not to; 7 days mirrors ORGANIZATION_INVITATION_TTL_DAYS.
        expires_at=None if accepted else pending_expiry,
    )
    it_session.add(membership)
    await it_session.commit()
    return membership


# ---------------------------------------------------------------------------
# list_for_user -- backs ListMyOrganizations
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.story("ORG.D1.OM.J1.A1")
async def test_list_for_user_returns_only_organizations_with_an_accepted_membership(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    caller = await _persist_user(it_session, it_user_service)
    owner = await _persist_user(it_session, it_user_service)
    org_a = await _persist_organization(it_session, created_by_user_id=owner, name="Avengers")
    org_b = await _persist_organization(it_session, created_by_user_id=owner, name="X-Men")
    await _persist_organization(it_session, created_by_user_id=owner, name="Midnight Suns")
    await _persist_membership(it_session, organization_id=org_a.id_, user_id=caller, invited_by_user_id=owner)
    # A pending invite is NOT membership -- it belongs to ListMyInvitations.
    await _persist_membership(
        it_session, organization_id=org_b.id_, user_id=caller, invited_by_user_id=owner, accepted=False
    )
    sut = SqlaOrganizationReader(it_session)

    result = await sut.list_for_user(caller, pagination=_DEFAULT_PAGINATION, sorting=_SORT_BY_CREATED_AT_ASC)

    assert result["total"] == 1
    assert [o["name"] for o in result["organizations"]] == ["Avengers"]


@pytest.mark.asyncio
@pytest.mark.story("ORG.D1.OM.J1.A1")
async def test_list_for_user_includes_the_description_the_callers_role_and_member_count(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    caller = await _persist_user(it_session, it_user_service)
    member_2 = await _persist_user(it_session, it_user_service)
    member_3 = await _persist_user(it_session, it_user_service)
    pending_invitee = await _persist_user(it_session, it_user_service)
    other_org_owner = await _persist_user(it_session, it_user_service)
    org_a = await _persist_organization(it_session, created_by_user_id=caller, name="Avengers")
    org_b = await _persist_organization(it_session, created_by_user_id=other_org_owner, name="X-Men")
    await _persist_membership(
        it_session,
        organization_id=org_a.id_,
        user_id=caller,
        invited_by_user_id=caller,
        role=OrganizationRole.ADMIN,
    )
    await _persist_membership(it_session, organization_id=org_a.id_, user_id=member_2, invited_by_user_id=caller)
    await _persist_membership(it_session, organization_id=org_a.id_, user_id=member_3, invited_by_user_id=caller)
    await _persist_membership(
        it_session, organization_id=org_a.id_, user_id=pending_invitee, invited_by_user_id=caller, accepted=False
    )
    # Another organization's member -- must never leak into org A's count.
    await _persist_membership(
        it_session,
        organization_id=org_b.id_,
        user_id=other_org_owner,
        invited_by_user_id=other_org_owner,
        role=OrganizationRole.OWNER,
    )
    sut = SqlaOrganizationReader(it_session)

    result = await sut.list_for_user(caller, pagination=_DEFAULT_PAGINATION, sorting=_SORT_BY_CREATED_AT_ASC)

    assert len(result["organizations"]) == 1
    organization = result["organizations"][0]
    assert organization["id"] == org_a.id_
    # Every organization explains itself, so the list carries it --
    # _persist_organization describes org A as "The Avengers.".
    assert organization["description"] == "The Avengers."
    assert organization["role"] == OrganizationRole.ADMIN
    # 3 accepted members (caller, member_2, member_3) -- the pending invite
    # and org B's owner don't count.
    assert organization["member_count"] == 3


@pytest.mark.asyncio
@pytest.mark.story("ORG.D1.OM.J1.A1")
async def test_list_for_user_paginates_and_reports_total(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    caller = await _persist_user(it_session, it_user_service)
    base = datetime.now(UTC)
    for i, name in enumerate(["Avengers", "X-Men", "Midnight Suns"]):
        organization = await _persist_organization(
            it_session, created_by_user_id=caller, name=name, created_at=base + timedelta(seconds=i)
        )
        await _persist_membership(
            it_session,
            organization_id=organization.id_,
            user_id=caller,
            invited_by_user_id=caller,
            role=OrganizationRole.OWNER,
        )
    sut = SqlaOrganizationReader(it_session)

    page_1 = await sut.list_for_user(
        caller, pagination=OffsetPaginationParams(limit=2, offset=0), sorting=_SORT_BY_CREATED_AT_ASC
    )
    page_2 = await sut.list_for_user(
        caller, pagination=OffsetPaginationParams(limit=2, offset=2), sorting=_SORT_BY_CREATED_AT_ASC
    )

    # total reflects the full matching set, not just the page size -- both
    # pages must agree on it.
    assert page_1["total"] == 3
    assert page_2["total"] == 3
    assert [o["name"] for o in page_1["organizations"]] == ["Avengers", "X-Men"]
    assert [o["name"] for o in page_2["organizations"]] == ["Midnight Suns"]


@pytest.mark.asyncio
@pytest.mark.story("ORG.D1.OM.J1.A1")
async def test_list_for_user_sorts_descending_when_requested(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    caller = await _persist_user(it_session, it_user_service)
    base = datetime.now(UTC)
    for i, name in enumerate(["Oldest", "Newest"]):
        organization = await _persist_organization(
            it_session, created_by_user_id=caller, name=name, created_at=base + timedelta(seconds=i)
        )
        await _persist_membership(
            it_session, organization_id=organization.id_, user_id=caller, invited_by_user_id=caller
        )
    sut = SqlaOrganizationReader(it_session)

    result = await sut.list_for_user(
        caller,
        pagination=_DEFAULT_PAGINATION,
        sorting=SortingParams(field="created_at", order=SortingOrder.DESC),
    )

    assert [o["name"] for o in result["organizations"]] == ["Newest", "Oldest"]


@pytest.mark.asyncio
@pytest.mark.story("ORG.D1.OM.J1.A1")
async def test_list_for_user_returns_empty_with_correct_total_for_a_user_with_no_organizations(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    caller = await _persist_user(it_session, it_user_service)
    sut = SqlaOrganizationReader(it_session)

    result = await sut.list_for_user(caller, pagination=_DEFAULT_PAGINATION, sorting=_SORT_BY_CREATED_AT_ASC)

    assert result == {"organizations": [], "total": 0, "limit": 50, "offset": 0}


# ---------------------------------------------------------------------------
# list_members -- backs ListOrganizationMembers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.story("ORG.D3.OM.J3.A1")
async def test_list_members_returns_accepted_and_pending_members_of_that_organization_only(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await _persist_user(it_session, it_user_service, username="tony_stark")
    invitee = await _persist_user(it_session, it_user_service, username="peter_parker")
    outsider = await _persist_user(it_session, it_user_service, username="charles_xavier")
    base = datetime.now(UTC)
    organization = await _persist_organization(it_session, created_by_user_id=owner, name="Avengers")
    other_organization = await _persist_organization(it_session, created_by_user_id=outsider, name="X-Men")
    await _persist_membership(
        it_session,
        organization_id=organization.id_,
        user_id=owner,
        invited_by_user_id=owner,
        role=OrganizationRole.OWNER,
        created_at=base,
    )
    pending = await _persist_membership(
        it_session,
        organization_id=organization.id_,
        user_id=invitee,
        invited_by_user_id=owner,
        accepted=False,
        created_at=base + timedelta(seconds=1),
    )
    # Another organization's member -- must never appear in this list.
    await _persist_membership(
        it_session,
        organization_id=other_organization.id_,
        user_id=outsider,
        invited_by_user_id=outsider,
        role=OrganizationRole.OWNER,
    )
    sut = SqlaOrganizationReader(it_session)

    result = await sut.list_members(organization.id_, pagination=_DEFAULT_PAGINATION, sorting=_SORT_BY_CREATED_AT_ASC)

    members = result["members"]
    assert [m["username"] for m in members] == ["tony_stark", "peter_parker"]
    assert members[0]["role"] == OrganizationRole.OWNER
    assert members[0]["accepted_at"] is not None
    assert members[1]["membership_id"] == pending.id_
    assert members[1]["role"] == OrganizationRole.MEMBER
    # accepted_at None = a still-pending invitation, shown as such.
    assert members[1]["accepted_at"] is None
    # expires_at lets admins see which invitations have lapsed; a real
    # member's row never expires.
    assert members[0]["expires_at"] is None
    assert pending.expires_at is not None
    assert members[1]["expires_at"] == pending.expires_at.value
    # username is the ONLY personal detail exposed -- every member can call
    # this query, so email/phone must never be part of a row. Pinning the
    # exact key set means a future column added here has to be a deliberate,
    # test-visible decision.
    assert set(members[0].keys()) == {"membership_id", "username", "role", "accepted_at", "expires_at", "created_at"}


@pytest.mark.asyncio
@pytest.mark.story("ORG.D3.OM.J3.A1")
async def test_list_members_member_count_counts_only_accepted_members(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await _persist_user(it_session, it_user_service)
    member = await _persist_user(it_session, it_user_service)
    invitee = await _persist_user(it_session, it_user_service)
    organization = await _persist_organization(it_session, created_by_user_id=owner)
    await _persist_membership(
        it_session,
        organization_id=organization.id_,
        user_id=owner,
        invited_by_user_id=owner,
        role=OrganizationRole.OWNER,
    )
    await _persist_membership(it_session, organization_id=organization.id_, user_id=member, invited_by_user_id=owner)
    await _persist_membership(
        it_session, organization_id=organization.id_, user_id=invitee, invited_by_user_id=owner, accepted=False
    )
    sut = SqlaOrganizationReader(it_session)

    result = await sut.list_members(organization.id_, pagination=_DEFAULT_PAGINATION, sorting=_SORT_BY_CREATED_AT_ASC)

    # total counts the ROWS being listed (pending invites included);
    # member_count counts actual MEMBERS (accepted only). They differ
    # exactly by the number of pending invitations.
    assert result["total"] == 3
    assert result["member_count"] == 2


@pytest.mark.asyncio
@pytest.mark.story("ORG.D3.OM.J3.A1")
async def test_list_members_paginates_and_reports_total(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await _persist_user(it_session, it_user_service, username="steve_rogers")
    base = datetime.now(UTC)
    organization = await _persist_organization(it_session, created_by_user_id=owner)
    await _persist_membership(
        it_session,
        organization_id=organization.id_,
        user_id=owner,
        invited_by_user_id=owner,
        role=OrganizationRole.OWNER,
        created_at=base,
    )
    for i, username in enumerate(["natasha_romanoff", "bruce_banner"], start=1):
        user_id = await _persist_user(it_session, it_user_service, username=username)
        await _persist_membership(
            it_session,
            organization_id=organization.id_,
            user_id=user_id,
            invited_by_user_id=owner,
            created_at=base + timedelta(seconds=i),
        )
    sut = SqlaOrganizationReader(it_session)

    page_1 = await sut.list_members(
        organization.id_, pagination=OffsetPaginationParams(limit=2, offset=0), sorting=_SORT_BY_CREATED_AT_ASC
    )
    page_2 = await sut.list_members(
        organization.id_, pagination=OffsetPaginationParams(limit=2, offset=2), sorting=_SORT_BY_CREATED_AT_ASC
    )

    assert page_1["total"] == 3
    assert page_2["total"] == 3
    # member_count is the organization's, not the page's -- same on both.
    assert page_1["member_count"] == 3
    assert page_2["member_count"] == 3
    assert [m["username"] for m in page_1["members"]] == ["steve_rogers", "natasha_romanoff"]
    assert [m["username"] for m in page_2["members"]] == ["bruce_banner"]


# ---------------------------------------------------------------------------
# list_invitations_for_user -- backs ListMyInvitations
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.story("ORG.D2.US.J3.A1")
async def test_list_invitations_for_user_returns_only_the_callers_pending_invitations(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    caller = await _persist_user(it_session, it_user_service)
    inviter = await _persist_user(it_session, it_user_service, username="nick_fury")
    someone_else = await _persist_user(it_session, it_user_service)
    org_a = await _persist_organization(it_session, created_by_user_id=inviter, name="Avengers")
    org_b = await _persist_organization(it_session, created_by_user_id=inviter, name="X-Men")
    org_c = await _persist_organization(it_session, created_by_user_id=inviter, name="Midnight Suns")
    invitation = await _persist_membership(
        it_session,
        organization_id=org_a.id_,
        user_id=caller,
        invited_by_user_id=inviter,
        role=OrganizationRole.ADMIN,
        accepted=False,
    )
    # Already accepted -- that's membership (ListMyOrganizations), not an invite.
    await _persist_membership(it_session, organization_id=org_b.id_, user_id=caller, invited_by_user_id=inviter)
    # Someone else's pending invite -- must never be visible to the caller.
    await _persist_membership(
        it_session, organization_id=org_c.id_, user_id=someone_else, invited_by_user_id=inviter, accepted=False
    )
    sut = SqlaOrganizationReader(it_session)

    result = await sut.list_invitations_for_user(
        caller, pagination=_DEFAULT_PAGINATION, sorting=_SORT_BY_CREATED_AT_ASC
    )

    assert result["total"] == 1
    assert len(result["invitations"]) == 1
    row = result["invitations"][0]
    # membership_id + organization_id are exactly what the accept route
    # (/organizations/{organization_id}/members/{membership_id}/accept/)
    # needs -- the whole point of this query.
    assert row["membership_id"] == invitation.id_
    assert row["organization_id"] == org_a.id_
    assert row["organization_name"] == "Avengers"
    # The invitee isn't a member yet, so this is where they learn what the
    # organization is before deciding to accept.
    assert row["organization_description"] == "The Avengers."
    assert row["role"] == OrganizationRole.ADMIN
    assert row["invited_by_username"] == "nick_fury"


@pytest.mark.asyncio
@pytest.mark.story("ORG.D2.US.J3.A1")
async def test_list_invitations_for_user_leaves_out_expired_invitations_and_shows_the_expiry(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # An expired invitation can no longer be accepted (410), so listing it as
    # "waiting for you" would be misleading. The live one carries its expiry,
    # so the invitee knows the deadline.
    caller = await _persist_user(it_session, it_user_service)
    inviter = await _persist_user(it_session, it_user_service)
    live_org = await _persist_organization(it_session, created_by_user_id=inviter, name="Avengers")
    lapsed_org = await _persist_organization(it_session, created_by_user_id=inviter, name="X-Men")
    live = await _persist_membership(
        it_session, organization_id=live_org.id_, user_id=caller, invited_by_user_id=inviter, accepted=False
    )
    await _persist_membership(
        it_session,
        organization_id=lapsed_org.id_,
        user_id=caller,
        invited_by_user_id=inviter,
        accepted=False,
        created_at=datetime.now(UTC) - timedelta(days=10),
        expires_at=datetime.now(UTC) - timedelta(days=3),
    )
    sut = SqlaOrganizationReader(it_session)

    result = await sut.list_invitations_for_user(
        caller, pagination=_DEFAULT_PAGINATION, sorting=_SORT_BY_CREATED_AT_ASC
    )

    assert result["total"] == 1
    assert [row["membership_id"] for row in result["invitations"]] == [live.id_]
    assert live.expires_at is not None
    assert result["invitations"][0]["expires_at"] == live.expires_at.value


# ---------------------------------------------------------------------------
# list_memberships_for_export -- backs ExportMyMemberships
# (docs/plans/17-security.md, Step 5b-2): every row of the caller's, whatever
# its state, because a data export holds everything kept about them.
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.story("SEC.D5.US.J1.A1")
async def test_list_memberships_for_export_returns_every_row_of_the_callers_oldest_first(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    caller = await _persist_user(it_session, it_user_service)
    inviter = await _persist_user(it_session, it_user_service, username="nick_fury")
    someone_else = await _persist_user(it_session, it_user_service)
    org_a = await _persist_organization(it_session, created_by_user_id=inviter, name="Avengers")
    org_b = await _persist_organization(it_session, created_by_user_id=inviter, name="X-Men")
    org_c = await _persist_organization(it_session, created_by_user_id=inviter, name="Midnight Suns")
    now = datetime.now(UTC)
    # Accepted, pending and expired: all three are data kept about the caller.
    accepted = await _persist_membership(
        it_session,
        organization_id=org_a.id_,
        user_id=caller,
        invited_by_user_id=inviter,
        role=OrganizationRole.ADMIN,
        created_at=now - timedelta(days=3),
    )
    pending = await _persist_membership(
        it_session,
        organization_id=org_b.id_,
        user_id=caller,
        invited_by_user_id=inviter,
        accepted=False,
        created_at=now - timedelta(days=2),
    )
    expired = await _persist_membership(
        it_session,
        organization_id=org_c.id_,
        user_id=caller,
        invited_by_user_id=inviter,
        accepted=False,
        created_at=now - timedelta(days=10),
        expires_at=now - timedelta(days=1),
    )
    # Someone else's row: never in the caller's export.
    await _persist_membership(it_session, organization_id=org_a.id_, user_id=someone_else, invited_by_user_id=inviter)
    sut = SqlaOrganizationReader(it_session)

    rows = await sut.list_memberships_for_export(caller, limit=50, offset=0)

    # Oldest first: the expired invitation, then the accepted membership, then the pending one.
    assert [row["membership_id"] for row in rows] == [expired.id_, accepted.id_, pending.id_]
    # Every column of the accepted membership's row.
    accepted_row = rows[1]
    assert accepted_row["organization_id"] == org_a.id_
    assert accepted_row["organization_name"] == "Avengers"
    assert accepted_row["role"] == OrganizationRole.ADMIN
    assert accepted_row["invited_by_username"] == "nick_fury"
    assert accepted_row["created_at"] == accepted.created_at.value
    assert accepted.accepted_at is not None
    assert accepted_row["accepted_at"] == accepted.accepted_at.value
    assert accepted_row["expires_at"] is None
    # A pending row has no acceptance and carries its expiry.
    assert pending.expires_at is not None
    assert (rows[2]["accepted_at"], rows[2]["expires_at"]) == (None, pending.expires_at.value)


@pytest.mark.asyncio
@pytest.mark.story("SEC.D5.US.J1.A1")
async def test_list_memberships_for_export_reads_the_page_asked_for(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    caller = await _persist_user(it_session, it_user_service)
    owner = await _persist_user(it_session, it_user_service)
    now = datetime.now(UTC)
    memberships = []
    for days_ago, name in ((3, "Avengers"), (2, "X-Men"), (1, "Midnight Suns")):
        organization = await _persist_organization(it_session, created_by_user_id=owner, name=name)
        memberships.append(
            await _persist_membership(
                it_session,
                organization_id=organization.id_,
                user_id=caller,
                invited_by_user_id=owner,
                created_at=now - timedelta(days=days_ago),
            )
        )
    sut = SqlaOrganizationReader(it_session)

    rows = await sut.list_memberships_for_export(caller, limit=2, offset=1)

    # Skips the oldest, then takes the next two.
    assert [row["membership_id"] for row in rows] == [memberships[1].id_, memberships[2].id_]


@pytest.mark.asyncio
@pytest.mark.story("SEC.D5.US.J1.A1")
async def test_list_memberships_for_export_keeps_a_row_whose_inviter_was_deleted(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # Since Step 5a a deleted inviter leaves invited_by_user_id NULL; the row is still the
    # caller's data, so it stays in the export, with no inviter's name.
    caller = await _persist_user(it_session, it_user_service)
    owner = await _persist_user(it_session, it_user_service)
    inviter = await _persist_user(it_session, it_user_service)
    organization = await _persist_organization(it_session, created_by_user_id=owner)
    membership = await _persist_membership(
        it_session, organization_id=organization.id_, user_id=caller, invited_by_user_id=inviter
    )
    await it_session.execute(delete(users_table).where(users_table.c.id == inviter))
    await it_session.commit()
    sut = SqlaOrganizationReader(it_session)

    rows = await sut.list_memberships_for_export(caller, limit=50, offset=0)

    assert [(row["membership_id"], row["invited_by_username"]) for row in rows] == [(membership.id_, None)]


# ---------------------------------------------------------------------------
# images_for -- the images every organization answer carries
# (docs/plans/12-file-storage.md, Step 8; Decision 38). The list and the two
# search adapters read organizations without their images; the query use cases
# then ask this one query for the images of the organizations they found.
# ---------------------------------------------------------------------------


async def _add_images(
    it_session: AsyncSession, organization_id: OrganizationId, *colors: str
) -> list[OrganizationImage]:
    # Added through the organization itself, the only way into its `images` field, loaded fresh and
    # under the lock as the upload use case does.
    it_session.expunge_all()
    organization = await SqlaOrganizationRepository(it_session).get_by_id(organization_id, for_update=True)
    assert organization is not None
    images = []
    for color in colors:
        content = f"the {color} image".encode()
        image = OrganizationImage(
            id_=OrganizationImageId(uuid4()),
            stored_file=StoredFile(
                storage_key=StorageKey.new(StorageVisibility.PUBLIC, f"organizations/{organization_id}/images", ".png"),
                filename=StoredFileName(f"{color}.png"),
                content_type="image/png",
                size_bytes=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
                width=512,
                height=256,
            ),
            created_at=UtcDatetime(datetime(2026, 12, 26, 9, 0, tzinfo=UTC)),
        )
        organization.add_image(image, max_images=10)
        images.append(image)
    await it_session.commit()
    return images


@pytest.mark.asyncio
@pytest.mark.story("FIL.D2.OM.J1.A2")
async def test_images_for_returns_each_asked_organizations_images_in_position_order(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await _persist_user(it_session, it_user_service)
    avengers = await _persist_organization(it_session, created_by_user_id=owner, name="Avengers")
    x_men = await _persist_organization(it_session, created_by_user_id=owner, name="X-Men")
    no_images = await _persist_organization(it_session, created_by_user_id=owner, name="Midnight Suns")
    not_asked = await _persist_organization(it_session, created_by_user_id=owner, name="Defenders")
    blue, _, _ = await _add_images(it_session, avengers.id_, "blue", "green", "yellow")
    await _add_images(it_session, x_men.id_, "red")
    await _add_images(it_session, not_asked.id_, "purple")
    sut = SqlaOrganizationReader(it_session)

    result = await sut.images_for([avengers.id_, x_men.id_, no_images.id_])

    # Keyed by organization; one without images has no entry, and one not asked for is never read.
    assert set(result) == {avengers.id_, x_men.id_}
    assert [image["filename"] for image in result[avengers.id_]] == ["blue.png", "green.png", "yellow.png"]
    assert [image["filename"] for image in result[x_men.id_]] == ["red.png"]
    # Every stored fact of the logo, its storage key included: the use case turns the key into the
    # image's link (FileLinks) and never sends the key itself (Decision 9).
    assert result[avengers.id_][0] == StoredOrganizationImageQm(
        id=blue.id_,
        storage_key=blue.stored_file.storage_key.value,
        filename="blue.png",
        content_type="image/png",
        size_bytes=blue.stored_file.size_bytes,
        sha256=blue.stored_file.sha256,
        width=512,
        height=256,
        position=0,
        created_at=blue.created_at.value,
    )


@pytest.mark.asyncio
@pytest.mark.story("FIL.D2.OM.J1.A2")
async def test_images_for_no_organizations_is_empty(it_session: AsyncSession) -> None:
    # An empty page of organizations asks for nothing, and gets nothing back.
    assert await SqlaOrganizationReader(it_session).images_for([]) == {}


# ---------------------------------------------------------------------------
# get_public_profile -- an organization's public profile, read only when its
# Owner or Admin made it public (docs/plans/18-public-profiles.md, Step 5;
# Decision 12). A private organization and an id nobody has look the same:
# None, which the query use case turns into one 404 (PUB.D3.AT.J1.A1).
# ---------------------------------------------------------------------------


async def _make_public(it_session: AsyncSession, organization_id: OrganizationId) -> None:
    it_session.expunge_all()
    organization = await SqlaOrganizationRepository(it_session).get_by_id(organization_id)
    assert organization is not None
    organization.visibility = Visibility.PUBLIC
    await it_session.commit()


@pytest.mark.asyncio
@pytest.mark.story("PUB.D1.VI.J1.A1")
async def test_get_public_profile_returns_a_public_organization_with_its_images_in_order(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await _persist_user(it_session, it_user_service)
    avengers = await _persist_organization(it_session, created_by_user_id=owner, name="Avengers")
    blue, _, _ = await _add_images(it_session, avengers.id_, "blue", "green", "yellow")
    await _make_public(it_session, avengers.id_)

    found = await SqlaOrganizationReader(it_session).get_public_profile(avengers.id_)

    assert found is not None
    assert found["id"] == avengers.id_
    assert found["name"] == "Avengers"
    assert found["description"] == "The Avengers."
    # The logo first, then the others in position order, each with every stored fact; the query
    # use case turns each storage key into the image's link.
    assert [image["filename"] for image in found["images"]] == ["blue.png", "green.png", "yellow.png"]
    assert found["images"][0]["storage_key"] == blue.stored_file.storage_key.value


@pytest.mark.asyncio
@pytest.mark.story("PUB.D3.AT.J1.A1")
async def test_get_public_profile_returns_none_for_a_private_organization(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await _persist_user(it_session, it_user_service)
    x_men = await _persist_organization(it_session, created_by_user_id=owner, name="X-Men")

    assert await SqlaOrganizationReader(it_session).get_public_profile(x_men.id_) is None


@pytest.mark.asyncio
@pytest.mark.story("PUB.D3.AT.J1.A1")
async def test_get_public_profile_returns_none_for_an_id_nobody_has(it_session: AsyncSession) -> None:
    assert await SqlaOrganizationReader(it_session).get_public_profile(create_organization_id()) is None
