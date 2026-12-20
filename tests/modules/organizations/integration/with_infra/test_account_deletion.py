from uuid import UUID

import httpx2
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.outbound.persistence_sqla.mappings.organization import organizations_table
from tests.base.integration.with_infra.account.constants import DELETE_ACCOUNT_ENDPOINT
from tests.modules.organizations.integration.with_infra.helpers import (
    Account,
    add_membership,
    create_organization_as,
    log_in,
    new_account,
)

# Deleting my account (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A3")

# Deleting an account that runs organizations, through the real app (docs/plans/17-security.md,
# Step 5d; Decisions 79 and 80): Organizations' participant refuses while the user is an
# organization's last Owner, unless they ask to delete it too, so no organization is ever left with
# nobody to run it (ORG.D3.OM.J3.A5).


async def _users(it_session: AsyncSession, account: Account) -> int:
    it_session.expire_all()
    statement = select(func.count()).select_from(users_table).where(users_table.c.id == account.user_id)
    return int(await it_session.scalar(statement) or 0)


async def _organizations(it_session: AsyncSession, organization_id: UUID) -> int:
    it_session.expire_all()
    statement = select(func.count()).select_from(organizations_table).where(organizations_table.c.id == organization_id)
    return int(await it_session.scalar(statement) or 0)


async def test_the_last_owner_is_refused_with_409_naming_the_organization_and_nothing_changes(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)

    r = await it_client.post(DELETE_ACCOUNT_ENDPOINT, json={"password": owner.password})

    # 409 Conflict: the account can't go while it alone runs something; the list tells a frontend
    # what to offer to hand over or delete.
    assert r.status_code == 409
    body = r.json()
    assert body["code"] == "HTTP_409_CONFLICT"
    assert body["sole_owned_items"] == [{"kind": "organization", "id": str(organization_id), "name": "Avengers"}]
    assert await _users(it_session, owner) == 1
    assert await _organizations(it_session, organization_id) == 1


async def test_asking_to_delete_them_too_deletes_the_organization_and_the_account(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    member = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    await add_membership(it_session, organization_id, member, OrganizationRole.MEMBER)

    r = await it_client.post(DELETE_ACCOUNT_ENDPOINT, json={"password": owner.password, "delete_sole_owned": True})

    assert r.status_code == 204
    assert await _users(it_session, owner) == 0
    assert await _organizations(it_session, organization_id) == 0
    # The member lost access with the organization, and keeps their own account.
    await log_in(it_client, member)
    assert (await it_client.get(f"/api/v1/organizations/{organization_id}/members/")).status_code == 404


async def test_an_organization_with_another_owner_needs_no_box_and_stays(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    co_owner = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    await add_membership(it_session, organization_id, co_owner, OrganizationRole.OWNER)

    r = await it_client.post(DELETE_ACCOUNT_ENDPOINT, json={"password": owner.password})

    assert r.status_code == 204
    assert await _users(it_session, owner) == 0
    # The co-owner still runs it.
    assert await _organizations(it_session, organization_id) == 1
