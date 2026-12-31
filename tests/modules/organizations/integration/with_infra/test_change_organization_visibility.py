from uuid import UUID

import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.visibility import Visibility
from app.modules.organizations.core.common.entities.organization import Organization, OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from tests.base.integration.with_infra.csrf import CSRF_HEADER
from tests.modules.organizations.integration.with_infra.constants import ORGANIZATIONS_ENDPOINT
from tests.modules.organizations.integration.with_infra.helpers import (
    add_membership,
    create_organization_as,
    log_in,
    new_account,
)

# ChangeOrganizationVisibility end to end (docs/plans/18-public-profiles.md, Step 4):
# PUT /api/v1/organizations/{organization_id}/visibility/, through the real HTTP stack, DI container
# and Postgres. The unit tests pin the rules; these prove the route, its status codes, and that the
# value really reaches the database.
pytestmark = [pytest.mark.story("PUB.D1.OM.J1.A1"), pytest.mark.story("PUB.D1.OM.J1.A2")]


def _visibility_url(organization_id: UUID) -> str:
    return f"{ORGANIZATIONS_ENDPOINT}{organization_id}/visibility/"


async def _stored_visibility(it_session: AsyncSession, organization_id: UUID) -> Visibility:
    # Always re-read from Postgres: the route ran in its own session.
    it_session.expire_all()
    organization = await it_session.get(Organization, OrganizationId(organization_id))
    assert organization is not None
    return organization.visibility


@pytest.mark.parametrize(
    "role",
    [
        pytest.param(OrganizationRole.ADMIN, id="admin"),
        pytest.param(OrganizationRole.OWNER, id="owner"),
    ],
)
async def test_an_admin_or_owner_makes_it_public_then_private_and_each_is_stored(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    role: OrganizationRole,
) -> None:
    owner = await new_account(it_session, it_user_service)
    caller = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    await add_membership(it_session, organization_id, caller, role)
    await log_in(it_client, caller)

    made_public = await it_client.put(_visibility_url(organization_id), json={"visibility": "public"})

    assert made_public.status_code == 200, made_public.text
    assert made_public.json() == {"id": str(organization_id), "visibility": "public"}
    assert await _stored_visibility(it_session, organization_id) is Visibility.PUBLIC

    made_private = await it_client.put(_visibility_url(organization_id), json={"visibility": "private"})

    assert made_private.status_code == 200, made_private.text
    assert made_private.json() == {"id": str(organization_id), "visibility": "private"}
    assert await _stored_visibility(it_session, organization_id) is Visibility.PRIVATE


@pytest.mark.story("PUB.D3.AT.J1.A3")
async def test_a_member_gets_403_and_it_stays_private(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    member = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    await add_membership(it_session, organization_id, member, OrganizationRole.MEMBER)
    await log_in(it_client, member)

    r = await it_client.put(_visibility_url(organization_id), json={"visibility": "public"})

    assert r.status_code == 403, r.text
    assert await _stored_visibility(it_session, organization_id) is Visibility.PRIVATE


@pytest.mark.story("PUB.D3.AT.J1.A3")
async def test_an_outsider_gets_404_and_it_stays_private(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    outsider = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    await log_in(it_client, outsider)

    r = await it_client.put(_visibility_url(organization_id), json={"visibility": "public"})

    assert r.status_code == 404, r.text
    # The use case's own message: a missing route's generic 404 can't produce it.
    assert "Organization not found." in r.text
    assert await _stored_visibility(it_session, organization_id) is Visibility.PRIVATE


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"visibility": "everyone"}, id="unknown_value"),
        pytest.param({"visibility": "PUBLIC"}, id="wrong_case"),
        pytest.param({}, id="missing"),
    ],
)
async def test_any_other_value_is_422_and_nothing_changes(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    body: dict[str, str],
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)

    r = await it_client.put(_visibility_url(organization_id), json=body)

    assert r.status_code == 422, r.text
    assert await _stored_visibility(it_session, organization_id) is Visibility.PRIVATE


@pytest.mark.story("PUB.D3.AT.J1.A4")
async def test_without_the_csrf_token_it_is_403_and_nothing_changes(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    del it_client.headers[CSRF_HEADER]

    r = await it_client.put(_visibility_url(organization_id), json={"visibility": "public"})

    assert r.status_code == 403, r.text
    assert await _stored_visibility(it_session, organization_id) is Visibility.PRIVATE


async def test_logged_out_it_is_401(it_client: httpx2.AsyncClient) -> None:
    # Never logged in: the session cookie is what every organization route needs first.
    r = await it_client.put(_visibility_url(UUID(int=1)), json={"visibility": "public"})

    assert r.status_code == 401, r.text
