from typing import Final

import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserRole
from app.base.core.common.entities.user import User
from app.base.core.common.services.user import UserService
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.factories import create_raw_password, create_user, create_user_with_password
from tests.base.integration.with_infra.search_index import make_accounts_searchable
from tests.base.integration.with_infra.users.constants import USERS_ENDPOINT

# Finding accounts as I type, and the search box's rules (docs/plans/user-stories/11-search-user-stories.md).
pytestmark = [pytest.mark.story("SCH.D2.AD.J1.A1"), pytest.mark.story("SCH.D1.US.J1.A1")]

# GET /api/v1/users/search/ through the real app (docs/plans/11-search.md, Step 4): the route, the
# use case, the dependency-injection wiring and the Postgres adapter together.

SEARCH_ENDPOINT: Final[str] = f"{USERS_ENDPOINT}search/"


async def _add_tony(it_session: AsyncSession, it_user_service: UserService) -> User:
    tony = create_user(it_user_service, raw_username="tony-stark", raw_email="tony.stark@starkindustries.com")
    it_session.add(tony)
    await it_session.commit()
    # Copied into Elasticsearch's index when the run uses it; nothing to do on Postgres.
    await make_accounts_searchable(it_session)
    return tony


async def test_an_admin_finds_an_account_with_the_users_lists_fields(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_admin: User,
    it_user_service: UserService,
) -> None:
    tony = await _add_tony(it_session, it_user_service)

    r = await it_client.get(SEARCH_ENDPOINT, params={"q": "ton"})

    assert r.status_code == 200
    payload = r.json()
    assert [user["id"] for user in payload["users"]] == [str(tony.id_)]
    assert set(payload["users"][0]) == {
        "id",
        "username",
        "email",
        "phone_number",
        "role",
        "is_active",
        "created_at",
        "updated_at",
        "description",
    }
    assert (payload["total"], payload["limit"], payload["offset"]) == (1, 20, 0)


async def test_not_logged_in_is_401(it_client: httpx2.AsyncClient, it_session: AsyncSession) -> None:
    r = await it_client.get(SEARCH_ENDPOINT, params={"q": "ton"})

    assert r.status_code == 401


@pytest.mark.parametrize("text", ["ton", "a"])
async def test_a_user_is_403_whatever_the_search_text(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    text: str,
) -> None:
    # 403, not 401: logged in, but the role is too low. And not 400 for "a": the role is checked
    # before the text.
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password, role=UserRole.USER)
    it_session.add(user)
    await it_session.commit()
    await authenticate(it_client, user.username.value, password)

    r = await it_client.get(SEARCH_ENDPOINT, params={"q": text})

    assert r.status_code == 403


async def test_text_that_breaks_the_search_rules_is_400(it_client: httpx2.AsyncClient, it_admin: User) -> None:
    r = await it_client.get(SEARCH_ENDPOINT, params={"q": "a"})

    assert r.status_code == 400


@pytest.mark.parametrize(
    "params",
    [
        pytest.param({}, id="no_q"),
        pytest.param({"q": "ton", "limit": 101}, id="limit_over_100"),
        pytest.param({"q": "ton", "offset": 9991, "limit": 10}, id="past_10000_deep"),
    ],
)
async def test_a_malformed_request_is_422(
    it_client: httpx2.AsyncClient, it_admin: User, params: dict[str, str | int]
) -> None:
    r = await it_client.get(SEARCH_ENDPOINT, params=params)

    assert r.status_code == 422


async def test_sql_typed_into_the_box_is_just_words(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_admin: User,
    it_user_service: UserService,
) -> None:
    # Only letters and digits reach the database (Decision 6): this is the words drop, table and
    # users, which no account matches all of. Never a 500.
    await _add_tony(it_session, it_user_service)

    r = await it_client.get(SEARCH_ENDPOINT, params={"q": "'); DROP TABLE users;--"})

    assert r.status_code == 200
    assert r.json()["total"] == 0
