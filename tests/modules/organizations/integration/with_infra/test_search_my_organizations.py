from typing import Final
from uuid import UUID

import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from tests.modules.organizations.integration.with_infra.constants import ORGANIZATIONS_ENDPOINT
from tests.modules.organizations.integration.with_infra.helpers import (
    add_membership,
    create_organization_as,
    log_in,
    member_url,
    members_url,
    new_account,
)
from tests.modules.organizations.integration.with_infra.search_index import make_organizations_searchable

# GET /api/v1/organizations/search/ through the real app (docs/plans/11-search.md, Step 6): the
# route, the use case, the dependency-injection wiring and the Postgres adapter together. The
# adapter's matching and scoping are tested in test_organization_search_adapters.py; these tests
# prove the wiring, the status codes, and one member's whole journey.

SEARCH_ENDPOINT: Final[str] = f"{ORGANIZATIONS_ENDPOINT}search/"


def _ids(response: httpx2.Response) -> list[UUID]:
    return [UUID(organization["id"]) for organization in response.json()["organizations"]]


@pytest.mark.story("SCH.D3.OM.J1.A1")
async def test_a_member_finds_their_organization_with_the_lists_fields(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # create_organization_as names every organization "Avengers", described as
    # "Earth's mightiest heroes.", and leaves its owner logged in.
    owner = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    await make_organizations_searchable(it_session)
    listed = (await it_client.get(ORGANIZATIONS_ENDPOINT)).json()["organizations"]

    r = await it_client.get(SEARCH_ENDPOINT, params={"q": "ave"})

    assert r.status_code == 200
    body = r.json()
    assert body["organizations"] == listed
    assert _ids(r) == [organization_id]
    assert (body["total"], body["limit"], body["offset"]) == (1, 20, 0)


@pytest.mark.story("SCH.D3.OM.J1.A2")
async def test_an_outsider_gets_an_empty_page(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # 200 with nothing, not 403 or 404: searching is allowed; there is just nothing of theirs.
    owner = await new_account(it_session, it_user_service)
    await create_organization_as(it_client, owner)
    # In Elasticsearch's index too, when the run uses it, so its empty answer is the privacy rule's.
    await make_organizations_searchable(it_session)
    outsider = await new_account(it_session, it_user_service)
    await log_in(it_client, outsider)

    r = await it_client.get(SEARCH_ENDPOINT, params={"q": "avengers"})

    assert r.status_code == 200
    assert r.json() == {"organizations": [], "total": 0, "limit": 20, "offset": 0}


@pytest.mark.story("SCH.D1.US.J1.A1")
async def test_not_logged_in_is_401(it_client: httpx2.AsyncClient, it_session: AsyncSession) -> None:
    r = await it_client.get(SEARCH_ENDPOINT, params={"q": "ave"})

    assert r.status_code == 401


@pytest.mark.story("SCH.D1.US.J1.A1")
@pytest.mark.parametrize(
    ("params", "status_code"),
    [
        pytest.param({"q": "a"}, 400, id="text_breaks_the_search_rules"),
        pytest.param({}, 422, id="no_q"),
        pytest.param({"q": "ave", "limit": 101}, 422, id="limit_over_100"),
        pytest.param({"q": "ave", "offset": 9991, "limit": 10}, 422, id="past_10000_deep"),
    ],
)
async def test_a_bad_request_is_refused(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    params: dict[str, str | int],
    status_code: int,
) -> None:
    member = await new_account(it_session, it_user_service)
    await log_in(it_client, member)

    r = await it_client.get(SEARCH_ENDPOINT, params=params)

    assert r.status_code == status_code


@pytest.mark.story("SCH.D3.OM.J1.A1")
@pytest.mark.story("SCH.D3.OM.J1.A2")
async def test_journey_invited_then_accepted_then_found_then_removed_then_gone(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # One member's whole journey through the real routes (AGENTS.md Clause 8.5(c)): a pending
    # invitation finds nothing, accepting makes the organization findable, and being removed makes
    # it vanish from search at once.
    owner = await new_account(it_session, it_user_service)
    member = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    await make_organizations_searchable(it_session)
    invited = await it_client.post(members_url(organization_id), json={"username": member.username})
    assert invited.status_code == 201
    membership_id = UUID(invited.json()["membership_id"])

    await log_in(it_client, member)
    assert _ids(await it_client.get(SEARCH_ENDPOINT, params={"q": "ave"})) == []

    accepted = await it_client.post(f"{member_url(organization_id, membership_id)}accept/")
    assert accepted.status_code == 204
    assert _ids(await it_client.get(SEARCH_ENDPOINT, params={"q": "ave"})) == [organization_id]

    await log_in(it_client, owner)
    removed = await it_client.delete(member_url(organization_id, membership_id))
    assert removed.status_code == 204

    await log_in(it_client, member)
    assert _ids(await it_client.get(SEARCH_ENDPOINT, params={"q": "ave"})) == []


@pytest.mark.story("SCH.D3.OM.J1.A2")
async def test_a_pending_invitee_finds_nothing(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    invitee = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    await make_organizations_searchable(it_session)
    await add_membership(it_session, organization_id, invitee, OrganizationRole.MEMBER, accepted=False)
    await log_in(it_client, invitee)

    r = await it_client.get(SEARCH_ENDPOINT, params={"q": "mightiest"})

    assert r.status_code == 200
    assert r.json()["total"] == 0
