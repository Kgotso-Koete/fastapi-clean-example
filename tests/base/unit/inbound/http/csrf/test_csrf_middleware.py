"""
The CSRF check (docs/plans/17-security.md, Step 2c; Decisions 6, 54 to 57; SEC.D2.AT.J1.A2).

SEC.D2.AT.J1.A2, an abuse case: an attacker wants to make a logged-in user's browser change their
account from the attacker's own site, so that they change the user's password or data without the
user knowing. A browser sends the user's cookies with any request to this app, even one another
site's page starts, so a cookie alone can't tell the user's own requests from forged ones.

The defense, OWASP's signed double-submit cookie: the app hands each client a token (in a cookie,
and in the body of GET /api/v1/account/csrf-token/), and every request that changes something
(POST, PUT, PATCH, DELETE) must send the same token back in the `X-CSRF-Token` header. Another
site can make the browser send the cookie, but can't read the token to put it in the header, so
its request is refused with 403 and its route never runs.

The token is tied to the session, so logging in or out swaps it: the response that starts or ends
a session carries a fresh token, in the cookie and in its own `X-CSRF-Token` header. The public API
(/public) is skipped, because browsers never add an API key on their own; and CSRF_ENABLED=false
switches the whole check off (Decision 55).

These tests build a small app with the middleware in front, as make_app does, with stand-in
routes that start, refresh and end a session the way the real login and log-out do (a session
cookie named `auth_token`). In these tests the session cookie's value is simply the session id;
the real app reads the id out of the signed session token.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
import pytest
from fastapi import FastAPI, Response

from app.base.inbound.http.csrf.middleware import CsrfMiddleware
from app.base.inbound.http.csrf.protection import CsrfProtection
from app.base.inbound.http.csrf.token_signer import ANONYMOUS, CsrfTokenSigner

pytestmark = pytest.mark.story("SEC.D2.AT.J1.A2")

_SECRET = b"a-test-pepper-of-at-least-32-bytes-long"
_SESSION_COOKIE = "auth_token"
_CSRF_COOKIE = "csrf_token"
_HEADER = "X-CSRF-Token"

_FORBIDDEN_BODY = {"code": "HTTP_403_FORBIDDEN", "message": "Missing or invalid CSRF token."}

_UNSAFE_METHODS = ["POST", "PUT", "PATCH", "DELETE"]


def _session_id_of(session_cookie: str) -> str | None:
    """The stand-in for reading the session id out of the session token: the value is the id."""
    return session_cookie or None


def _protection() -> CsrfProtection:
    return CsrfProtection(
        signer=CsrfTokenSigner(secret=_SECRET),
        session_cookie_name=_SESSION_COOKIE,
        session_id_of=_session_id_of,
        cookie_name=_CSRF_COOKIE,
        cookie_secure=False,
        cookie_samesite="lax",
    )


class _App:
    """The test app, with a tally of how many times a route that changes something actually ran."""

    def __init__(self, *, enabled: bool = True) -> None:
        self.changes = 0
        self.app = FastAPI()

        @self.app.api_route("/thing/", methods=["GET", *_UNSAFE_METHODS])
        async def thing() -> str:
            self.changes += 1
            return "OK"

        @self.app.post("/public/thing/")
        async def public_thing() -> str:
            self.changes += 1
            return "OK"

        @self.app.post("/log-in/")
        async def log_in(response: Response) -> str:
            # Starts a session, as AuthCookieMiddleware does after a successful login.
            response.set_cookie(_SESSION_COOKIE, "new-session")
            return "OK"

        @self.app.post("/refresh/")
        async def refresh(response: Response) -> str:
            # Re-sends the same session, as a session nearing its idle limit is renewed.
            response.set_cookie(_SESSION_COOKIE, "current-session")
            return "OK"

        @self.app.post("/log-out/")
        async def log_out(response: Response) -> str:
            # Ends the session, as logging out does.
            response.delete_cookie(_SESSION_COOKIE)
            return "OK"

        # Added last, so it runs first, as make_app adds it after the cookie middleware.
        self.app.add_middleware(CsrfMiddleware, protection=_protection(), enabled=enabled)

    @asynccontextmanager
    async def client(self) -> AsyncIterator[httpx2.AsyncClient]:
        transport = httpx2.ASGITransport(app=self.app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


def _token_for(binding: str) -> str:
    return CsrfTokenSigner(secret=_SECRET).issue(binding)


def _cookies(**cookies: str) -> dict[str, str]:
    """A Cookie header carrying exactly these cookies, the way a browser sends them."""
    return {"Cookie": "; ".join(f"{name}={value}" for name, value in cookies.items())}


async def test_a_request_that_changes_nothing_needs_no_token() -> None:
    sut = _App()

    async with sut.client() as client:
        response = await client.get("/thing/")

    assert response.status_code == 200


@pytest.mark.parametrize("method", _UNSAFE_METHODS)
async def test_a_request_that_changes_something_without_a_token_gets_403_and_changes_nothing(method: str) -> None:
    # What a forged request from another site looks like: the browser sent the cookies, but no
    # header, because the other site can't read the token.
    sut = _App()
    token = _token_for(ANONYMOUS)

    async with sut.client() as client:
        response = await client.request(method, "/thing/", headers=_cookies(csrf_token=token))

    assert response.status_code == 403
    assert response.json() == _FORBIDDEN_BODY
    assert sut.changes == 0


async def test_a_token_in_the_header_but_not_in_the_cookie_gets_403() -> None:
    sut = _App()

    async with sut.client() as client:
        response = await client.post("/thing/", headers={_HEADER: _token_for(ANONYMOUS)})

    assert response.status_code == 403
    assert sut.changes == 0


async def test_a_header_that_doesnt_match_the_cookie_gets_403() -> None:
    # Two genuine tokens, but different ones: the header must repeat the cookie exactly.
    sut = _App()

    async with sut.client() as client:
        response = await client.post(
            "/thing/",
            headers={**_cookies(csrf_token=_token_for(ANONYMOUS)), _HEADER: _token_for(ANONYMOUS)},
        )

    assert response.status_code == 403
    assert sut.changes == 0


async def test_a_token_this_server_didnt_sign_gets_403_even_when_header_and_cookie_match() -> None:
    # Someone who could plant a cookie (a neighbouring subdomain, say) still can't make a token
    # this server accepts without its key.
    sut = _App()
    forged = CsrfTokenSigner(secret=b"a-key-the-attacker-made-up-000000000").issue(ANONYMOUS)

    async with sut.client() as client:
        response = await client.post("/thing/", headers={**_cookies(csrf_token=forged), _HEADER: forged})

    assert response.status_code == 403
    assert sut.changes == 0


async def test_a_logged_out_client_with_a_matching_token_gets_through() -> None:
    sut = _App()
    token = _token_for(ANONYMOUS)

    async with sut.client() as client:
        response = await client.post("/thing/", headers={**_cookies(csrf_token=token), _HEADER: token})

    assert response.status_code == 200
    assert sut.changes == 1


async def test_a_logged_in_client_with_its_sessions_token_gets_through() -> None:
    sut = _App()
    token = _token_for("session:current-session")

    async with sut.client() as client:
        response = await client.post(
            "/thing/",
            headers={**_cookies(auth_token="current-session", csrf_token=token), _HEADER: token},
        )

    assert response.status_code == 200
    assert sut.changes == 1


async def test_a_token_from_before_login_is_refused_once_logged_in() -> None:
    # Logging in swaps the token: one made before login (perhaps planted by another site, to log
    # the user in as someone else) stops working.
    sut = _App()
    token = _token_for(ANONYMOUS)

    async with sut.client() as client:
        response = await client.post(
            "/thing/",
            headers={**_cookies(auth_token="current-session", csrf_token=token), _HEADER: token},
        )

    assert response.status_code == 403
    assert sut.changes == 0


async def test_a_session_cookie_that_isnt_a_session_counts_as_logged_out() -> None:
    # A session cookie whose id can't be read (garbage, or signed by someone else) is no session:
    # the request is judged as a logged-out one, so an anonymous token is the one that matches.
    sut = _App()
    token = _token_for(ANONYMOUS)

    async with sut.client() as client:
        response = await client.post(
            "/thing/",
            headers={**_cookies(auth_token="", csrf_token=token), _HEADER: token},
        )

    assert response.status_code == 200


async def test_the_public_api_needs_no_token() -> None:
    # /public is called with an API key in a header, which a browser never adds on its own, so
    # another site can't forge a request there.
    sut = _App()

    async with sut.client() as client:
        response = await client.post("/public/thing/")

    assert response.status_code == 200
    assert sut.changes == 1


async def test_starting_a_session_hands_out_a_fresh_token_tied_to_it() -> None:
    sut = _App()
    token = _token_for(ANONYMOUS)

    async with sut.client() as client:
        response = await client.post("/log-in/", headers={**_cookies(csrf_token=token), _HEADER: token})

    assert response.status_code == 200
    fresh = response.headers[_HEADER]
    assert CsrfTokenSigner(secret=_SECRET).is_valid(fresh, "session:new-session")
    # The same token goes into the cookie, so the next request's header and cookie match.
    assert response.cookies[_CSRF_COOKIE] == fresh


async def test_the_fresh_token_cookie_is_httponly_and_for_the_whole_site() -> None:
    # Clients get the token from a response (the token route, or the X-CSRF-Token header), never
    # by reading the cookie, so no script in a page needs to, or can.
    sut = _App()
    token = _token_for(ANONYMOUS)

    async with sut.client() as client:
        response = await client.post("/log-in/", headers={**_cookies(csrf_token=token), _HEADER: token})

    [csrf_cookie] = [h for h in response.headers.get_list("set-cookie") if h.startswith(f"{_CSRF_COOKIE}=")]
    attributes = [part.strip().lower() for part in csrf_cookie.split(";")[1:]]
    assert "httponly" in attributes
    assert "path=/" in attributes
    assert "samesite=lax" in attributes


async def test_ending_a_session_hands_out_a_fresh_logged_out_token() -> None:
    sut = _App()
    token = _token_for("session:current-session")

    async with sut.client() as client:
        response = await client.post(
            "/log-out/",
            headers={**_cookies(auth_token="current-session", csrf_token=token), _HEADER: token},
        )

    assert response.status_code == 200
    assert CsrfTokenSigner(secret=_SECRET).is_valid(response.headers[_HEADER], ANONYMOUS)


async def test_renewing_the_same_session_keeps_the_token() -> None:
    # A session renewed near its idle limit is still the same session, so the client's token keeps
    # working and no new one is handed out.
    sut = _App()
    token = _token_for("session:current-session")

    async with sut.client() as client:
        response = await client.post(
            "/refresh/",
            headers={**_cookies(auth_token="current-session", csrf_token=token), _HEADER: token},
        )

    assert response.status_code == 200
    assert _HEADER not in response.headers


async def test_switched_off_it_checks_nothing_and_hands_out_nothing() -> None:
    # CSRF_ENABLED=false (Decision 55): off means off, for comparing the app's behaviour with and
    # without the check; production refuses to start this way.
    sut = _App(enabled=False)

    async with sut.client() as client:
        write = await client.post("/thing/")
        log_in = await client.post("/log-in/")

    assert write.status_code == 200
    assert sut.changes == 1
    assert _HEADER not in log_in.headers
