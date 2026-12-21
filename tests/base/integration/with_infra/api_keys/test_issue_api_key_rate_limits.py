"""
The login limits on the route that issues an API key, through the real entrypoint
(docs/plans/17-security.md, Decisions 61 and 62).

`POST /public/v1/api-keys/` checks a username or email address and a password, so it's a login in
all but name, and counts under the login's own rules: past the limit it answers 429, and a guess
through the HTTP login uses up the same tries as a guess here. SEC.D1.AT.J1.A1, an abuse case: an
attacker wants to try thousands of passwords against one username, so that they take over that
account.

These tests build make_app_with_public_api, the app docker-entrypoint.sh starts, so the private
login and the public API share one store of counts, as they do in production. Small limits replace
the settings' defaults: 3 failures per username, in a day rather than 15 minutes (Decision 63; see
one_day_windows.py). Each test starts with every table emptied.
"""

from collections.abc import AsyncIterator

import asgi_lifespan
import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.base.main.config.settings import AlertSettings, AppSettings, RateLimitSettings
from app.base.main.run_public_api import make_app_with_public_api
from tests.base.integration.with_infra.account.constants import LOG_IN_ENDPOINT
from tests.base.integration.with_infra.csrf import follow_csrf_contract
from tests.base.integration.with_infra.factories import create_raw_password, create_user_with_password
from tests.base.integration.with_infra.one_day_windows import ONE_DAY_S

pytestmark = [pytest.mark.usefixtures("it_db_clean"), pytest.mark.story("SEC.D1.AT.J1.A1")]

_STARTUP_TIMEOUT_S = 30
# Mounted at /public, as in production.
_ISSUE_API_KEY_ENDPOINT = "/public/v1/api-keys/"
_PER_USERNAME = 3
_WRONG_PASSWORD = "Wrong-Password-1"
_TOO_MANY_ATTEMPTS = "Too many attempts. Please try again later."


@pytest.fixture
async def app_client() -> AsyncIterator[httpx2.AsyncClient]:
    """The real entrypoint, started as uvicorn starts it, with a client that follows the CSRF contract."""
    app = make_app_with_public_api(
        app_settings=AppSettings(DEBUG_MODE=False),
        alert_settings=AlertSettings(ENABLED=False),
        rate_limit_settings=RateLimitSettings(LOGIN_PER_USERNAME=_PER_USERNAME, LOGIN_WINDOW_S=ONE_DAY_S),
    )
    async with (
        asgi_lifespan.LifespanManager(app, startup_timeout=_STARTUP_TIMEOUT_S),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as client,
    ):
        # The private login needs a CSRF token (Step 2c); the public API is exempt.
        await follow_csrf_contract(client)
        yield client


async def _issue_api_key(client: httpx2.AsyncClient, identifier: str, password: str) -> httpx2.Response:
    return await client.post(
        _ISSUE_API_KEY_ENDPOINT, json={"identifier": identifier, "password": password, "expires_in_days": 30}
    )


async def test_past_the_username_limit_the_api_key_route_answers_429_even_to_the_right_password(
    app_client: httpx2.AsyncClient, it_session: AsyncSession, it_user_service: UserService
) -> None:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    # 3 wrong passwords are let through to the password check, and each gets the usual 401.
    for _ in range(_PER_USERNAME):
        assert (await _issue_api_key(app_client, user.username.value, _WRONG_PASSWORD)).status_code == 401

    refused = await _issue_api_key(app_client, user.username.value, password)

    # The 4th is refused before its password is checked, as at the login: the same 429, the same
    # fixed wait of the whole window and the same message.
    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == str(ONE_DAY_S)
    assert refused.json()["message"] == _TOO_MANY_ATTEMPTS


async def test_failed_logins_use_up_the_same_tries_as_the_api_key_route(
    app_client: httpx2.AsyncClient, it_session: AsyncSession, it_user_service: UserService
) -> None:
    # The attacker spends every try on the private login, then turns to the public API's route with
    # the right password: one count per account, whichever door the guesses came through.
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    for _ in range(_PER_USERNAME):
        response = await app_client.post(
            LOG_IN_ENDPOINT, json={"identifier": user.username.value, "password": _WRONG_PASSWORD}
        )
        assert response.status_code == 401

    refused = await _issue_api_key(app_client, user.username.value, password)

    assert refused.status_code == 429
