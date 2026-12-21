"""
The session cookie's name and attributes, as a browser receives them (docs/plans/17-security.md,
Steps 2a and 2e).

A cookie's attributes are instructions to the browser, sent in the `Set-Cookie` header with the
cookie itself. These tests log in for real and read that header back, the way a browser would see
it, rather than trusting the settings that should produce it.

SEC.D2.AT.J1.A4, an abuse case: an attacker wants to read a user's session cookie with script
they've slipped into a page, so that they can act as the user. It's stopped by `HttpOnly`: the
browser keeps the cookie away from every script in the page, while still sending it with each
request. This was built before plan 17 (the original author's CookieSettings.HTTPONLY, true by
default), so its test passed on its first run: there was no RED to see.

SEC.D2.AT.J1.A1, an abuse case: an attacker wants to read a user's session cookie off the
network, so that they can act as the user. It's stopped by `Secure` (HTTPS only) and the
`__Host-` name, which a browser accepts only on a Secure cookie with `Path=/` and no `Domain`
(Decision 52: the prefix follows COOKIE_SECURE, so a laptop on plain HTTP keeps `auth_token`).
Logging out must delete the cookie with the same `Secure` flag, or a browser ignores the deletion
of a `__Host-` cookie and the user stays logged in on that browser. Those tests build the app with
COOKIE_SECURE=true and talk to it over https://, as a browser does in production; the client's
cookie jar, like a browser's, sends a Secure cookie only over HTTPS.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asgi_lifespan
import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.base.main.config.settings import AppSettings, CookieSettings
from app.base.main.run import make_app
from tests.base.integration.with_infra.account.constants import (
    AUTH_COOKIE_NAME,
    LOG_IN_ENDPOINT,
    LOG_OUT_ENDPOINT,
    PROFILE_ENDPOINT,
)
from tests.base.integration.with_infra.csrf import follow_csrf_contract
from tests.base.integration.with_infra.factories import create_raw_password, create_user_with_password

# The name a Secure session cookie gets (Decision 52).
SECURE_COOKIE_NAME = f"__Host-{AUTH_COOKIE_NAME}"

_STARTUP_TIMEOUT_S = 30


def _cookie_attributes(response: httpx2.Response, cookie_name: str) -> list[str]:
    """
    The attributes of the one Set-Cookie header for `cookie_name` ("HttpOnly", "Path=/",
    "SameSite=lax", ...), lowercased: attribute names are compared without regard to case, as
    browsers do.
    """
    set_cookie_headers = response.headers.get_list("set-cookie")
    [header] = [header for header in set_cookie_headers if header.startswith(f"{cookie_name}=")]
    return [part.strip().lower() for part in header.split(";")[1:]]


@asynccontextmanager
async def _secure_cookie_client() -> AsyncIterator[httpx2.AsyncClient]:
    """
    The app built with COOKIE_SECURE=true, as in production, started as uvicorn starts it, with a
    client that talks to it over https://.
    """
    app = make_app(app_settings=AppSettings(DEBUG_MODE=False), cookie_settings=CookieSettings(SECURE=True))
    async with (
        asgi_lifespan.LifespanManager(app, startup_timeout=_STARTUP_TIMEOUT_S),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="https://test") as client,
    ):
        # Every write needs a CSRF token (docs/plans/17-security.md, Step 2c); over https its
        # cookie is __Host-csrf_token, which the client's cookie jar sends back like a browser.
        await follow_csrf_contract(client)
        yield client


async def _create_user(it_session: AsyncSession, it_user_service: UserService) -> tuple[str, str]:
    """A new active user in the database; returns their username and password."""
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    return user.username.value, password


@pytest.mark.story("SEC.D2.AT.J1.A1")
async def test_a_secure_session_cookie_is_named_host_and_sent_secure_for_the_whole_site(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    username, password = await _create_user(it_session, it_user_service)

    async with _secure_cookie_client() as client:
        r = await client.post(LOG_IN_ENDPOINT, json={"identifier": username, "password": password})

    assert r.status_code == 200
    attributes = _cookie_attributes(r, SECURE_COOKIE_NAME)
    # What a browser requires of a __Host- cookie: Secure, Path=/, and no Domain.
    assert "secure" in attributes
    assert "path=/" in attributes
    assert not any(attribute.startswith("domain=") for attribute in attributes)
    assert "httponly" in attributes


@pytest.mark.story("SEC.D2.AT.J1.A1")
async def test_a_secure_session_cookie_keeps_the_user_logged_in(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # The routes and the session code read the cookie under the same __Host- name the login set,
    # so a logged-in request works: the name is the same everywhere.
    username, password = await _create_user(it_session, it_user_service)

    async with _secure_cookie_client() as client:
        await client.post(LOG_IN_ENDPOINT, json={"identifier": username, "password": password})
        r = await client.get(PROFILE_ENDPOINT)

    assert r.status_code == 200
    assert r.json()["username"] == username


@pytest.mark.story("SEC.D2.AT.J1.A1")
async def test_logging_out_deletes_the_secure_session_cookie_with_the_same_flags(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # A browser ignores a deletion of a __Host- cookie that isn't itself sent Secure with Path=/,
    # and would keep the user logged in on that browser.
    username, password = await _create_user(it_session, it_user_service)

    async with _secure_cookie_client() as client:
        await client.post(LOG_IN_ENDPOINT, json={"identifier": username, "password": password})
        r = await client.delete(LOG_OUT_ENDPOINT)
        cookies_left = list(client.cookies.keys())

    assert r.status_code == 204
    attributes = _cookie_attributes(r, SECURE_COOKIE_NAME)
    assert "max-age=0" in attributes  # the instruction to delete it now
    assert "secure" in attributes
    assert "path=/" in attributes
    assert "httponly" in attributes
    assert SECURE_COOKIE_NAME not in cookies_left


@pytest.mark.story("SEC.D2.AT.J1.A1")
async def test_a_session_cookie_that_isnt_secure_keeps_its_name_on_plain_http(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # Development, over plain http://, with COOKIE_SECURE=false: a browser would refuse a __Host-
    # cookie without Secure, so the cookie keeps the name COOKIE_NAME gives it.
    username, password = await _create_user(it_session, it_user_service)

    r = await it_client.post(LOG_IN_ENDPOINT, json={"identifier": username, "password": password})

    assert r.status_code == 200
    assert "secure" not in _cookie_attributes(r, AUTH_COOKIE_NAME)


@pytest.mark.story("SEC.D2.AT.J1.A4")
async def test_the_session_cookie_is_sent_httponly(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    username, password = await _create_user(it_session, it_user_service)

    r = await it_client.post(LOG_IN_ENDPOINT, json={"identifier": username, "password": password})

    assert r.status_code == 200
    assert "httponly" in _cookie_attributes(r, AUTH_COOKIE_NAME)
