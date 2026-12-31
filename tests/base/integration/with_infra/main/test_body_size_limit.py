"""
The request body size limit on the real entrypoint (docs/plans/17-security.md, Step 1h; Decision 40).

These tests build make_app_with_public_api, the app docker-entrypoint.sh starts, with a small body
limit (1 KiB), and prove what only the whole app can show: the limit covers the private app and
/public alike, its 413 has the app's usual error shape on both, and a request refused for its
body is still counted by the request limits, which run just before it. The counts are kept in the
real Postgres table; each test starts with every table emptied (it_db_clean), the counts included.
The address comes from the range set aside for documentation (RFC 5737).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asgi_lifespan
import httpx2
import pytest
from fastapi import FastAPI

from app.base.main.config.settings import AppSettings, RateLimitSettings
from app.base.main.run_public_api import make_app_with_public_api
from tests.base.integration.with_infra.account.constants import LOG_IN_ENDPOINT
from tests.base.integration.with_infra.csrf import follow_csrf_contract

pytestmark = [pytest.mark.usefixtures("it_db_clean"), pytest.mark.story("SEC.D1.AT.J2.A2")]

ALICE = "203.0.113.7"  # a caller on the internet

_LIMIT = 1024  # 1 KiB, so the bodies stay small
_STARTUP_TIMEOUT_S = 30

_CONTENT_TOO_LARGE_BODY = {
    "code": "HTTP_413_CONTENT_TOO_LARGE",
    "message": "Request body is too large.",
}

# A login whose password field alone is bigger than the limit.
_HUGE_LOGIN = {"identifier": "nobody", "password": "x" * (_LIMIT + 1)}


def _make_app(rate_limit_settings: RateLimitSettings) -> FastAPI:
    """The real entrypoint, with the limits the test sets."""
    return make_app_with_public_api(app_settings=AppSettings(DEBUG_MODE=False), rate_limit_settings=rate_limit_settings)


@asynccontextmanager
async def _running_client(app: FastAPI) -> AsyncIterator[httpx2.AsyncClient]:
    """Starts the app as uvicorn does (its lifespan), with a client whose requests come from ALICE."""
    async with (
        asgi_lifespan.LifespanManager(app, startup_timeout=_STARTUP_TIMEOUT_S),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app, client=(ALICE, 51000)), base_url="http://test"
        ) as client,
    ):
        yield client


async def test_a_body_over_the_limit_gets_413_in_the_apps_shape_on_the_private_app() -> None:
    app = _make_app(RateLimitSettings(MAX_BODY_BYTES=_LIMIT))

    async with _running_client(app) as client:
        # With its CSRF token, as a frontend sends it: since docs/plans/12-file-storage.md
        # (Decisions 28 and 29) the front door lets in an upload's larger body, so a write without
        # the token is refused by the CSRF check (403) before any route reads its body.
        await follow_csrf_contract(client)
        response = await client.post(LOG_IN_ENDPOINT, json=_HUGE_LOGIN)

    assert response.status_code == 413
    assert response.json() == _CONTENT_TOO_LARGE_BODY


async def test_a_body_over_the_limit_gets_413_in_the_apps_shape_on_the_public_api() -> None:
    # /public has its own app and its own error handling (it's mounted inside the private app), so
    # the same limit and the same answer there are proved separately. Its openapi.json route reads
    # no body, so this also shows that a route which ignores the body is no way round the limit.
    app = _make_app(RateLimitSettings(MAX_BODY_BYTES=_LIMIT))

    async with _running_client(app) as client:
        response = await client.request("GET", "/public/openapi.json", content=b"x" * (_LIMIT + 1))

    assert response.status_code == 413
    assert response.json() == _CONTENT_TOO_LARGE_BODY


async def test_switched_off_a_body_over_the_limit_reaches_the_route() -> None:
    # RATE_LIMIT_BODY_SIZE_ENABLED=false (docs/plans/17-security.md, Decision 55): the middleware
    # isn't added at all, so the same oversized request as above gets the route's own answer.
    app = _make_app(RateLimitSettings(MAX_BODY_BYTES=_LIMIT, BODY_SIZE_ENABLED=False))

    async with _running_client(app) as client:
        response = await client.request("GET", "/public/openapi.json", content=b"x" * (_LIMIT + 1))

    assert response.status_code == 200


async def test_a_body_under_the_limit_is_untouched() -> None:
    # A normal wrong login, well under the limit, still gets the login's own answer.
    app = _make_app(RateLimitSettings(MAX_BODY_BYTES=_LIMIT))

    async with _running_client(app) as client:
        # A login needs a CSRF token, as any write does (docs/plans/17-security.md, Step 2c).
        await follow_csrf_contract(client)
        response = await client.post(LOG_IN_ENDPOINT, json={"identifier": "nobody", "password": "Wrong-Password-1"})

    assert response.status_code == 401


async def test_a_request_refused_for_its_body_is_still_counted_by_the_request_limits() -> None:
    # The request limits run just before the body limit (Decision 40), so a script sending huge
    # bodies fills its own count like any other caller: with a limit of two requests a minute (the
    # CSRF token's request, then the huge login), its next, ordinary request is refused.
    app = _make_app(RateLimitSettings(MAX_BODY_BYTES=_LIMIT, REQUESTS_PER_IP_PER_MINUTE=2))

    async with _running_client(app) as client:
        # The token first, so the login reaches its body limit rather than the CSRF check (see the
        # first test).
        await follow_csrf_contract(client)
        too_large = await client.post(LOG_IN_ENDPOINT, json=_HUGE_LOGIN)
        # The CSRF token route, open to anyone (not /metrics, which needs a token once
        # METRICS_TOKEN is set, Decision 65).
        next_request = await client.get("/api/v1/account/csrf-token/")

    assert too_large.status_code == 413
    assert next_request.status_code == 429
