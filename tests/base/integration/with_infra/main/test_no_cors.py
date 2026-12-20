"""
No cross-origin reads (docs/plans/17-security.md, Step 2e).

SEC.D2.AT.J1.A5, an abuse case: an attacker wants a script on their own site to read a logged-in
user's API responses, so that they can steal the user's data. A browser lets a page's script
read a response from another site only if that response says so, in CORS headers
(`Access-Control-Allow-Origin`, and `Access-Control-Allow-Credentials` for one sent with the
user's cookie). This app sends none, so the browser hands nothing to the other site's script. It
is like an nginx server with no `add_header Access-Control-Allow-Origin` line at all.

Plan 18's frontend may need CORS, if it runs on another origin; then it gets an exact list of
allowed origins, never `*` with credentials (the stories file says so). Until then, these tests
make sure no CORS header appears by accident.

Built before plan 17, so these tests passed on their first run: there was no RED to see. They use
make_app_with_public_api, the app docker-entrypoint.sh starts, so the private app and /public are
both covered. Every request is counted by the request limits in the real Postgres table, so each
test starts with every table emptied (it_db_clean).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asgi_lifespan
import httpx2
import pytest

from app.base.main.config.settings import AppSettings, RateLimitSettings
from app.base.main.run_public_api import make_app_with_public_api
from tests.base.integration.with_infra.account.constants import LOG_IN_ENDPOINT

pytestmark = [pytest.mark.usefixtures("it_db_clean"), pytest.mark.story("SEC.D2.AT.J1.A5")]

_STARTUP_TIMEOUT_S = 30

# The site the attacker's script runs on, from the domain set aside for examples (RFC 2606).
_ATTACKER_ORIGIN = "https://attacker.example"


@asynccontextmanager
async def _running_client() -> AsyncIterator[httpx2.AsyncClient]:
    """The real entrypoint, started as uvicorn starts it (its lifespan), with a client in front."""
    app = make_app_with_public_api(app_settings=AppSettings(DEBUG_MODE=False), rate_limit_settings=RateLimitSettings())
    async with (
        asgi_lifespan.LifespanManager(app, startup_timeout=_STARTUP_TIMEOUT_S),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


def _cors_headers(response: httpx2.Response) -> list[str]:
    """Every CORS header in the response, by name: there should be none."""
    return [name for name in response.headers if name.lower().startswith("access-control-")]


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", LOG_IN_ENDPOINT),  # a private route
        ("GET", "/public/openapi.json"),  # a public API route
    ],
)
async def test_a_request_from_another_site_gets_no_cors_headers(method: str, path: str) -> None:
    # A browser adds the Origin header to a script's request to another site. The answer still
    # comes back (a server can't stop a request being sent), but without CORS headers the browser
    # refuses to hand it to the script.
    async with _running_client() as client:
        response = await client.request(method, path, headers={"Origin": _ATTACKER_ORIGIN}, json={})

    assert _cors_headers(response) == []


async def test_a_preflight_from_another_site_gets_no_cors_headers() -> None:
    # Before a script sends JSON with the user's cookie to another site, the browser first asks
    # permission with an OPTIONS "preflight". With no CORS headers in the answer, permission is
    # refused, and the real request is never sent.
    async with _running_client() as client:
        response = await client.options(
            LOG_IN_ENDPOINT,
            headers={
                "Origin": _ATTACKER_ORIGIN,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )

    assert _cors_headers(response) == []
