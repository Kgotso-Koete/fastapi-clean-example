"""
The security headers on the real entrypoint (docs/plans/17-security.md, Step 2d; SEC.D2.AT.J1.A3,
and HSTS from SEC.D2.AT.J1.A1).

These tests build make_app_with_public_api, the app docker-entrypoint.sh starts, and prove what
only the whole app can show: the headers are on the private app's responses and on /public's,
on a refusal from the middlewares in front of the routes (the body limit's 413), and on the
documentation pages with their own, narrower Content-Security-Policy; and HSTS is sent in
production only. What each header means is in the middleware's own docstring and its unit tests.

Every request is counted by the request limits, in the real Postgres table, so each test starts
with every table emptied (it_db_clean). The address comes from the range set aside for
documentation (RFC 5737).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

import asgi_lifespan
import httpx2
import pytest
from fastapi import FastAPI

from app.base.main.config.settings import AppSettings, RateLimitSettings, SecurityHeadersSettings
from app.base.main.run_public_api import make_app_with_public_api
from tests.base.integration.with_infra.account.constants import LOG_IN_ENDPOINT
from tests.base.integration.with_infra.csrf import follow_csrf_contract

pytestmark = [pytest.mark.usefixtures("it_db_clean"), pytest.mark.story("SEC.D2.AT.J1.A3")]

ALICE = "203.0.113.7"  # a caller on the internet

_STARTUP_TIMEOUT_S = 30

# The headers every API response carries (the middleware's unit tests prove each one on its own).
_API_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "cache-control": "no-store",
    "content-security-policy": "default-src 'none'; frame-ancestors 'none'",
}

_HSTS = "max-age=63072000; includeSubDomains"


def _make_app(
    *,
    environment: Literal["development", "production"] = "development",
    rate_limit_settings: RateLimitSettings | None = None,
    security_headers_enabled: bool = True,
) -> FastAPI:
    """The real entrypoint, in the environment the test sets."""
    return make_app_with_public_api(
        app_settings=AppSettings(DEBUG_MODE=False, ENVIRONMENT=environment),
        rate_limit_settings=rate_limit_settings or RateLimitSettings(),
        security_headers_settings=SecurityHeadersSettings(ENABLED=security_headers_enabled),
    )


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


def _assert_api_headers(response: httpx2.Response) -> None:
    for name, value in _API_HEADERS.items():
        assert response.headers.get(name) == value, name


async def test_a_private_app_response_carries_the_security_headers() -> None:
    # A wrong login: an ordinary API answer from a private route, here a 401.
    async with _running_client(_make_app()) as client:
        # A login needs a CSRF token, as any write does (docs/plans/17-security.md, Step 2c).
        await follow_csrf_contract(client)
        response = await client.post(LOG_IN_ENDPOINT, json={"identifier": "nobody", "password": "Wrong-Password-1"})

    assert response.status_code == 401
    _assert_api_headers(response)


async def test_a_public_api_response_carries_the_security_headers() -> None:
    # /public is its own app mounted inside the private one; the middleware wraps the outer app,
    # so it covers /public too.
    async with _running_client(_make_app()) as client:
        response = await client.get("/public/openapi.json")

    assert response.status_code == 200
    _assert_api_headers(response)


async def test_a_refusal_from_the_body_limit_carries_the_security_headers() -> None:
    # The body limit answers before any route runs; the headers are added outside it, so its 413
    # carries them too, as do the request limits' 429 and the overload guard's 503.
    app = _make_app(rate_limit_settings=RateLimitSettings(MAX_BODY_BYTES=1024))

    async with _running_client(app) as client:
        # With its CSRF token, so the login reaches its body limit: without it, the CSRF check
        # refuses it first (docs/plans/12-file-storage.md, Decisions 28 and 29).
        await follow_csrf_contract(client)
        response = await client.post(LOG_IN_ENDPOINT, json={"identifier": "nobody", "password": "x" * 2048})

    assert response.status_code == 413
    _assert_api_headers(response)


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/public/docs", "/public/redoc"])
async def test_a_documentation_page_gets_only_frame_ancestors_in_its_csp(path: str) -> None:
    # In development both apps serve Swagger UI and ReDoc, which load from a CDN.
    async with _running_client(_make_app()) as client:
        response = await client.get(path)

    assert response.status_code == 200
    assert response.headers.get("content-security-policy") == "frame-ancestors 'none'"
    assert response.headers.get("x-frame-options") == "DENY"


async def test_switched_off_no_security_header_is_sent() -> None:
    # SECURITY_HEADERS_ENABLED=false (docs/plans/17-security.md, Decision 55), to compare a
    # browser's behaviour with and without them on a laptop: the middleware isn't added at all.
    async with _running_client(_make_app(security_headers_enabled=False)) as client:
        response = await client.get("/public/openapi.json")

    assert response.status_code == 200
    for name in _API_HEADERS:
        assert name not in response.headers, name


@pytest.mark.story("SEC.D2.AT.J1.A1")
async def test_hsts_is_sent_in_production() -> None:
    async with _running_client(_make_app(environment="production")) as client:
        response = await client.get("/public/openapi.json")

    assert response.headers.get("strict-transport-security") == _HSTS


@pytest.mark.story("SEC.D2.AT.J1.A1")
async def test_hsts_is_not_sent_in_development() -> None:
    async with _running_client(_make_app(environment="development")) as client:
        response = await client.get("/public/openapi.json")

    assert "strict-transport-security" not in response.headers
