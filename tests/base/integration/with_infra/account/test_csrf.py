"""
The CSRF check through the real app (docs/plans/17-security.md, Step 2c; Decisions 6, 54 to 57).

SEC.D2.AT.J1.A2, an abuse case: an attacker wants to make a logged-in user's browser change their
account from the attacker's own site, so that they change the user's password or data without the
user knowing. It's stopped by a CSRF token every client must echo in the `X-CSRF-Token` header on
every request that changes something. The middleware's rules are proved on their own in
tests/base/unit/inbound/http/csrf/; these tests prove the real app's wiring: the token route, the
token tied to the real signed session, login and log-out handing out fresh tokens, /public
skipped, and the CSRF_ENABLED switch.

The contract a client follows (Decision 57):
1. GET /api/v1/account/csrf-token/ answers {"csrf_token": "..."} and sets the token's cookie.
2. Every POST, PUT, PATCH and DELETE sends that token in the X-CSRF-Token header.
3. A response that logs in or out carries a fresh token in its own X-CSRF-Token header.

These tests use clients that don't follow the contract on their own, so each step is visible. The
rest of the suite's clients follow it automatically, as a frontend would
(tests/base/integration/with_infra/csrf.py).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asgi_lifespan
import httpx2
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.main.config.settings import AppSettings, CookieSettings, CsrfSettings
from app.base.main.run import make_app
from app.base.main.run_public_api import make_app_with_public_api
from app.base.outbound.auth_ctx.model import AuthSession
from tests.base.integration.with_infra.account.constants import (
    LOG_IN_ENDPOINT,
    LOG_OUT_ENDPOINT,
    PROFILE_ENDPOINT,
)
from tests.base.integration.with_infra.csrf import CSRF_HEADER, CSRF_TOKEN_ENDPOINT
from tests.base.integration.with_infra.factories import create_raw_now, create_raw_password, create_user_with_password

pytestmark = pytest.mark.story("SEC.D2.AT.J1.A2")

_STARTUP_TIMEOUT_S = 30

_FORBIDDEN_BODY = {"code": "HTTP_403_FORBIDDEN", "message": "Missing or invalid CSRF token."}


def _cookie_app(*, csrf_enabled: bool = True, cookie_secure: bool = False) -> FastAPI:
    return make_app(
        app_settings=AppSettings(DEBUG_MODE=False),
        cookie_settings=CookieSettings(SECURE=cookie_secure),
        csrf_settings=CsrfSettings(ENABLED=csrf_enabled),
    )


@asynccontextmanager
async def _client(app: FastAPI, *, base_url: str = "http://test") -> AsyncIterator[httpx2.AsyncClient]:
    """The app started as uvicorn starts it (its lifespan), with a client that does nothing for CSRF."""
    async with (
        asgi_lifespan.LifespanManager(app, startup_timeout=_STARTUP_TIMEOUT_S),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=base_url) as client,
    ):
        yield client


async def _create_user(it_session: AsyncSession, it_user_service: UserService) -> tuple[str, str]:
    """A new active user in the database; returns their username and password."""
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    return user.username.value, password


async def _fetch_token(client: httpx2.AsyncClient) -> str:
    response = await client.get(CSRF_TOKEN_ENDPOINT)
    assert response.status_code == 200
    token: str = response.json()["csrf_token"]
    return token


async def test_the_token_route_hands_out_a_token_and_sets_its_cookie() -> None:
    async with _client(_cookie_app()) as client:
        response = await client.get(CSRF_TOKEN_ENDPOINT)

    assert response.status_code == 200
    token = response.json()["csrf_token"]
    assert token
    # The cookie holds the same value, so the header the client sends back can be compared with it.
    assert response.cookies["csrf_token"] == token


async def test_logging_in_without_a_token_is_refused_and_starts_no_session(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # Login CSRF: another site logging the user's browser into the attacker's account, so whatever
    # the user then types lands in the attacker's account. Logging in needs a token too.
    username, password = await _create_user(it_session, it_user_service)

    async with _client(_cookie_app()) as client:
        response = await client.post(LOG_IN_ENDPOINT, json={"identifier": username, "password": password})
        profile = await client.get(PROFILE_ENDPOINT)

    assert response.status_code == 403
    assert response.json() == _FORBIDDEN_BODY
    assert profile.status_code == 401


async def test_a_write_without_the_token_is_refused_and_changes_nothing(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # A forged log-out from another site: the browser sends the session cookie, but no header.
    username, password = await _create_user(it_session, it_user_service)

    async with _client(_cookie_app()) as client:
        token = await _fetch_token(client)
        await client.post(
            LOG_IN_ENDPOINT,
            json={"identifier": username, "password": password},
            headers={CSRF_HEADER: token},
        )
        forged = await client.delete(LOG_OUT_ENDPOINT)
        profile = await client.get(PROFILE_ENDPOINT)

    assert forged.status_code == 403
    assert forged.json() == _FORBIDDEN_BODY
    # Still logged in: the refused log-out never reached its route.
    assert profile.status_code == 200


async def test_logging_in_hands_out_a_fresh_token_and_retires_the_old_one(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    username, password = await _create_user(it_session, it_user_service)

    async with _client(_cookie_app()) as client:
        old_token = await _fetch_token(client)
        log_in = await client.post(
            LOG_IN_ENDPOINT,
            json={"identifier": username, "password": password},
            headers={CSRF_HEADER: old_token},
        )
        fresh_token = log_in.headers[CSRF_HEADER]
        with_old = await client.delete(LOG_OUT_ENDPOINT, headers={CSRF_HEADER: old_token})
        with_fresh = await client.delete(LOG_OUT_ENDPOINT, headers={CSRF_HEADER: fresh_token})

    assert log_in.status_code == 200
    assert fresh_token != old_token
    assert with_old.status_code == 403
    assert with_fresh.status_code == 204
    # Logging out hands out a fresh, logged-out token in turn.
    assert with_fresh.headers[CSRF_HEADER] not in (old_token, fresh_token)


async def test_a_session_that_has_idled_out_gets_401_not_403(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # The token is tied to the session's id, not to its idle timer: once the session has idled
    # out, a write with the token still passes the CSRF check and gets the usual 401, which tells
    # a frontend to send the user to the login page.
    username, password = await _create_user(it_session, it_user_service)

    async with _client(_cookie_app()) as client:
        token = await _fetch_token(client)
        log_in = await client.post(
            LOG_IN_ENDPOINT,
            json={"identifier": username, "password": password},
            headers={CSRF_HEADER: token},
        )
        auth_session = (await it_session.execute(select(AuthSession))).scalar_one()
        auth_session.expiration = UtcDatetime(create_raw_now())
        await it_session.commit()
        response = await client.delete(LOG_OUT_ENDPOINT, headers={CSRF_HEADER: log_in.headers[CSRF_HEADER]})

    assert response.status_code == 401


async def test_the_public_api_needs_no_token() -> None:
    # /public is called with an API key, a header a browser never adds on its own: a write there
    # without a CSRF token is judged on its API key alone (401 here, with no key at all).
    async with _client(make_app_with_public_api(app_settings=AppSettings(DEBUG_MODE=False))) as client:
        response = await client.delete("/public/v1/api-keys/00000000-0000-0000-0000-000000000000/")

    assert response.status_code == 401


async def test_switched_off_a_write_without_a_token_goes_through(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # CSRF_ENABLED=false (Decision 55), for comparing the app's behaviour with and without the
    # check on a laptop; production refuses to start this way.
    username, password = await _create_user(it_session, it_user_service)

    async with _client(_cookie_app(csrf_enabled=False)) as client:
        response = await client.post(LOG_IN_ENDPOINT, json={"identifier": username, "password": password})

    assert response.status_code == 200
    assert CSRF_HEADER not in response.headers


async def test_with_a_secure_cookie_the_token_cookie_is_named_host() -> None:
    # In production (COOKIE_SECURE=true) the token's cookie is __Host-csrf_token and Secure, like
    # the session cookie (Decision 52), so a neighbouring subdomain can't plant one.
    async with _client(_cookie_app(cookie_secure=True), base_url="https://test") as client:
        response = await client.get(CSRF_TOKEN_ENDPOINT)

    set_cookie_headers = response.headers.get_list("set-cookie")
    [csrf_cookie] = [header for header in set_cookie_headers if header.startswith("__Host-csrf_token=")]
    attributes = [part.strip().lower() for part in csrf_cookie.split(";")[1:]]
    assert "secure" in attributes
    assert "path=/" in attributes
