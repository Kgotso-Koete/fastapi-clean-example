"""
The request limits on the real entrypoint (docs/plans/17-security.md, Step 1g; Decisions 37 to 39).

These tests build make_app_with_public_api, the app docker-entrypoint.sh starts, with small limits,
and send requests as if from chosen machines (the test client's `client` option sets the address
the connection comes from, like running curl on that machine). They prove what only the whole app
can show: one count covers the private app and /public, the middleware's 429 looks exactly like
the login limit's, a forged X-Forwarded-For header changes nothing, and the real health probes go
uncounted. The counts are kept in the real Postgres table; each test starts with every table
emptied (it_db_clean), the counts included. The addresses come from the ranges set aside for
documentation (RFC 5737), so none of them belongs to anyone real.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asgi_lifespan
import httpx2
import pytest
from dishka import Provider
from fastapi import FastAPI

from app.base.main.config.settings import AppSettings, RateLimitSettings
from app.base.main.run_public_api import make_app_with_public_api
from app.base.outbound.adapters.api_key_identity_provider import API_KEY_HEADER_NAME
from tests.base.integration.with_infra.account.constants import LOG_IN_ENDPOINT
from tests.base.integration.with_infra.csrf import follow_csrf_contract
from tests.base.integration.with_infra.one_day_windows import ONE_DAY_S, OneDayRequestLimits
from tests.base.integration.with_infra.unreachable_postgres import RateLimitStoreIsDown

pytestmark = pytest.mark.usefixtures("it_db_clean")

ALICE = "203.0.113.7"  # a caller on the internet
BOB = "198.51.100.9"  # another caller, somewhere else
CAROL = "192.0.2.44"  # a third

# On the private app, open to anyone by design: the CSRF token route. Not /metrics, which needs a
# token once METRICS_TOKEN is set (docs/plans/17-security.md, Decision 65).
PRIVATE_ROUTE = "/api/v1/account/csrf-token/"
PUBLIC_ROUTE = "/public/openapi.json"  # on the public API, mounted at /public

_STARTUP_TIMEOUT_S = 30


def _make_app(*di_providers: Provider, rate_limit_settings: RateLimitSettings) -> FastAPI:
    """
    The real entrypoint, with the limits the test sets, and no proxy trusted (APP_TRUSTED_PROXIES
    empty). The request limits' windows are a day long (OneDayRequestLimits; Decision 63), so a
    minute starting part-way through a test can't let an extra request in.
    """
    return make_app_with_public_api(
        *di_providers,
        OneDayRequestLimits(),
        app_settings=AppSettings(DEBUG_MODE=False),
        rate_limit_settings=rate_limit_settings,
    )


@asynccontextmanager
async def _running(app: FastAPI) -> AsyncIterator[None]:
    """Starts the app as uvicorn does (its lifespan), for as long as the test needs it."""
    async with asgi_lifespan.LifespanManager(app, startup_timeout=_STARTUP_TIMEOUT_S):
        yield


@asynccontextmanager
async def _client(app: FastAPI, *, caller: str = ALICE) -> AsyncIterator[httpx2.AsyncClient]:
    """A client whose requests come from the machine at `caller`."""
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app, client=(caller, 51000)), base_url="http://test"
    ) as client:
        yield client


@pytest.mark.story("SEC.D1.AT.J2.A1")
async def test_one_count_covers_the_private_app_and_the_public_api() -> None:
    # Decision 37: the middleware sits in front of both apps, so a caller's requests to either one
    # fill one count, and a request to /public is counted once, not once per app.
    app = _make_app(rate_limit_settings=RateLimitSettings(REQUESTS_PER_IP_PER_MINUTE=3))

    async with _running(app), _client(app) as client:
        allowed = [await client.get(PRIVATE_ROUTE), await client.get(PRIVATE_ROUTE), await client.get(PUBLIC_ROUTE)]
        refused = await client.get(PUBLIC_ROUTE)

    assert [response.status_code for response in allowed] == [200, 200, 200]
    assert refused.status_code == 429
    # The whole window, here a day (the real one is a minute, pinned in test_rate_limits.py).
    assert refused.headers["Retry-After"] == str(ONE_DAY_S)


@pytest.mark.story("SEC.D1.AT.J2.A1")
async def test_the_request_limits_429_looks_exactly_like_the_login_limits() -> None:
    # Every abuse limit answers the same way from outside, so an attacker can't tell which one
    # stopped them. Here the login limit refuses the 2nd wrong login, then the request limit
    # refuses the 6th request (the 1st fetches the CSRF token every write needs, Step 2c): their
    # bodies are the same.
    app = _make_app(
        rate_limit_settings=RateLimitSettings(LOGIN_PER_IP=1, LOGIN_WINDOW_S=ONE_DAY_S, REQUESTS_PER_IP_PER_MINUTE=5)
    )
    wrong_login = {"identifier": "nobody", "password": "Wrong-Password-1"}

    async with _running(app), _client(app) as client:
        await follow_csrf_contract(client)
        await client.post(LOG_IN_ENDPOINT, json=wrong_login)
        login_refused = await client.post(LOG_IN_ENDPOINT, json=wrong_login)
        await client.get(PRIVATE_ROUTE)
        await client.get(PRIVATE_ROUTE)
        request_refused = await client.get(PRIVATE_ROUTE)

    assert login_refused.status_code == 429
    assert request_refused.status_code == 429
    assert request_refused.json() == login_refused.json()


@pytest.mark.story("SEC.D1.AT.J2.A1")
@pytest.mark.story("SEC.D1.AT.J2.A4")
async def test_switched_off_no_request_is_refused() -> None:
    # RATE_LIMIT_REQUESTS_ENABLED=false (docs/plans/17-security.md, Decision 55): the middleware
    # isn't added at all, so with a limit of one request a minute, the 2nd and 3rd still get in.
    app = _make_app(rate_limit_settings=RateLimitSettings(REQUESTS_PER_IP_PER_MINUTE=1, REQUESTS_ENABLED=False))

    async with _running(app), _client(app) as client:
        responses = [await client.get(PRIVATE_ROUTE) for _ in range(3)]

    assert [response.status_code for response in responses] == [200, 200, 200]


@pytest.mark.story("SEC.D1.AT.J2.A1")
async def test_a_forged_x_forwarded_for_header_doesnt_escape_the_limit() -> None:
    # SEC.D1.T5. No proxy is trusted, so a script claiming a fresh address in X-Forwarded-For on
    # every request is still counted by the address it really connects from (Step 0a).
    app = _make_app(rate_limit_settings=RateLimitSettings(REQUESTS_PER_IP_PER_MINUTE=1))

    async with _running(app), _client(app, caller=BOB) as client:
        await client.get(PRIVATE_ROUTE, headers={"X-Forwarded-For": "1.2.3.4"})
        refused = await client.get(PRIVATE_ROUTE, headers={"X-Forwarded-For": "1.2.3.5"})

    assert refused.status_code == 429


@pytest.mark.story("SEC.D1.AT.J2.A1")
async def test_the_real_health_probes_are_never_counted() -> None:
    # Decision 39, on the app's own probe routes: a Docker healthcheck asking every few seconds
    # never gets a 429, and leaves the caller's count untouched.
    app = _make_app(rate_limit_settings=RateLimitSettings(REQUESTS_PER_IP_PER_MINUTE=1))

    async with _running(app), _client(app) as client:
        probes = [await client.get(probe) for probe in ("/livez/", "/healthz/", "/livez/", "/healthz/")]
        ordinary = await client.get(PRIVATE_ROUTE)

    assert [response.status_code for response in probes] == [200, 200, 200, 200]
    assert ordinary.status_code == 200


@pytest.mark.story("SEC.D1.AT.J2.A1")
async def test_while_the_store_is_down_requests_get_through() -> None:
    # Fails open (the plan's D1 research, item 7): with the counts' database unreachable, the API
    # keeps answering, rather than an outage of the counter taking every route down.
    app = _make_app(RateLimitStoreIsDown(), rate_limit_settings=RateLimitSettings(REQUESTS_PER_IP_PER_MINUTE=1))

    async with _running(app), _client(app) as client:
        responses = [await client.get(PRIVATE_ROUTE), await client.get(PRIVATE_ROUTE)]

    assert [response.status_code for response in responses] == [200, 200]


@pytest.mark.story("SEC.D1.AT.J2.A4")
async def test_one_api_key_is_limited_across_many_ip_addresses_before_it_is_checked() -> None:
    # Decision 38: the X-API-Key header's text is counted at the front door, from whichever machine
    # it comes, before the public API looks the key up. This key is made up, so the first two get
    # the public API's own 401; the third is refused by the limit before any lookup.
    app = _make_app(rate_limit_settings=RateLimitSettings(REQUESTS_PER_KEY_PER_MINUTE=2))
    headers = {API_KEY_HEADER_NAME: "made-up-key"}
    profile = "/public/v1/account/profile/"

    async with _running(app):
        async with _client(app, caller=ALICE) as client:
            first = await client.get(profile, headers=headers)
        async with _client(app, caller=BOB) as client:
            second = await client.get(profile, headers=headers)
        async with _client(app, caller=CAROL) as client:
            refused = await client.get(profile, headers=headers)

    assert [first.status_code, second.status_code] == [401, 401]
    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == str(ONE_DAY_S)
