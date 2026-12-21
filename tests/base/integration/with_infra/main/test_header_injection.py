"""
Text a client sends never splits a response into extra headers (docs/plans/17-security.md, Step 3h;
Decision 66).

SEC.D3.AT.J2.A3, an abuse case: an attacker wants to get their input into a response header, so that
they split the response. A header ends at a line break (CR LF), so if a route copied client text
into a header, say a redirect's Location taken from `?next=`, an attacker would send
`?next=/home%0D%0ASet-Cookie: auth_token=attackers-session` and the response would carry a second
header of their choosing: here a cookie that logs the victim into the attacker's account. No route
copies client text into a header today; every header value the app sends is made by the server.
These tests send that attack everywhere a client can put text, through the real entrypoint, so a
future route that echoes client text into a header fails here.

Built before plan 17, so these tests pass on their first run: no RED possible. Every request is
counted by the request limits in the real Postgres table, so each test starts with every table
emptied.
"""

from collections.abc import AsyncIterator

import asgi_lifespan
import httpx2
import pytest

from app.base.main.config.settings import AppSettings
from app.base.main.run_public_api import make_app_with_public_api
from app.base.outbound.adapters.api_key_identity_provider import API_KEY_HEADER_NAME
from tests.base.integration.with_infra.account.constants import LOG_IN_ENDPOINT
from tests.base.integration.with_infra.csrf import follow_csrf_contract

pytestmark = [pytest.mark.usefixtures("it_db_clean"), pytest.mark.story("SEC.D3.AT.J2.A3")]

_STARTUP_TIMEOUT_S = 30
# A line break, then the header the attacker wants added.
_INJECTION = "\r\nSet-Cookie: injected=attackers-session"
_INJECTION_IN_A_URL = "%0D%0ASet-Cookie:%20injected=attackers-session"


@pytest.fixture
async def client() -> AsyncIterator[httpx2.AsyncClient]:
    """The real entrypoint, started as uvicorn starts it, with a client that follows the CSRF contract."""
    app = make_app_with_public_api(app_settings=AppSettings(DEBUG_MODE=False))
    async with (
        asgi_lifespan.LifespanManager(app, startup_timeout=_STARTUP_TIMEOUT_S),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as client,
    ):
        # The login below is a write, so it needs a CSRF token (Step 2c).
        await follow_csrf_contract(client)
        yield client


def _assert_not_split(response: httpx2.Response) -> None:
    """No header the attacker wrote, and no line break inside any header's value."""
    for name, value in response.headers.multi_items():
        assert "injected" not in name.lower()
        assert "injected" not in value
        assert "\r" not in value
        assert "\n" not in value


async def test_a_line_break_in_the_path_adds_no_header(client: httpx2.AsyncClient) -> None:
    response = await client.get(f"/api/v1/account/csrf-token/{_INJECTION_IN_A_URL}")

    _assert_not_split(response)


async def test_a_line_break_in_the_query_adds_no_header_to_the_redirect(client: httpx2.AsyncClient) -> None:
    # GET / is the app's one redirect: its Location is always /docs, whatever the query says.
    response = await client.get("/", params={"next": f"/home{_INJECTION}"})

    assert response.headers["location"] == "/docs"
    _assert_not_split(response)


async def test_a_line_break_in_a_request_header_adds_no_header(client: httpx2.AsyncClient) -> None:
    # X-Forwarded-For is read by the trusted-proxy rule and the request limits (Steps 0a and 1g).
    response = await client.get("/api/v1/account/csrf-token/", headers={"X-Forwarded-For": f"203.0.113.7{_INJECTION}"})

    _assert_not_split(response)


async def test_a_line_break_in_a_login_body_adds_no_header(client: httpx2.AsyncClient) -> None:
    # The login answers with a cookie and a fresh CSRF token on success, so it's where a copied
    # username would do the most harm.
    response = await client.post(
        LOG_IN_ENDPOINT, json={"identifier": f"peter-parker{_INJECTION}", "password": "Wrong-Password-1"}
    )

    _assert_not_split(response)


async def test_a_line_break_in_an_api_key_adds_no_header(client: httpx2.AsyncClient) -> None:
    # The public API reads the X-API-Key header, and the request limits count its text (Step 1g).
    response = await client.get(
        "/public/v1/account/profile/", headers={API_KEY_HEADER_NAME: f"ak_made-up-key{_INJECTION}"}
    )

    _assert_not_split(response)
