"""
The overload guard on the real entrypoint (docs/plans/17-security.md, Step 1i; Decisions 41 to 43).

These tests build make_app_with_public_api, the app docker-entrypoint.sh starts, with room for one
request in flight, and hold one request on purpose to fill it. The request is held inside the
request limits (Step 1g), by a rate-limit store that waits for the test before it counts anything,
which also proves Decision 41's order: the guard runs before the request limits, so their work is
part of what it caps, and a request it turns away never reaches the store at all.

What only the whole app can show: the setting reaches the guard, the guard covers the private app
and /public alike, and the real health probes get through a full process.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

import asgi_lifespan
import httpx2
import pytest
from dishka import Provider, Scope
from fastapi import FastAPI

from app.base.core.common.ports.rate_limit_store import RateLimitStore, WindowCounts
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.main.config.settings import AppSettings, RateLimitSettings
from app.base.main.run_public_api import make_app_with_public_api

pytestmark = pytest.mark.story("SEC.D1.AT.J2.A3")

ALICE = "203.0.113.7"  # a caller on the internet, from the range set aside for documentation
# On the private app, open to anyone by design: the CSRF token route. Not /metrics, which needs a
# token once METRICS_TOKEN is set (docs/plans/17-security.md, Decision 65).
PRIVATE_ROUTE = "/api/v1/account/csrf-token/"

_STARTUP_TIMEOUT_S = 30
_WAIT_S = 5

_SERVICE_UNAVAILABLE_BODY = {
    "code": "HTTP_503_SERVICE_UNAVAILABLE",
    "message": "Service temporarily unavailable. Please try again later.",
}


class _HeldStore(RateLimitStore):
    """
    A rate-limit store that holds every request at its first count until the test releases it,
    and tallies how many counts it was asked for. Nothing is stored: every key is always on its
    first hit, so the request limits never refuse.
    """

    def __init__(self) -> None:
        self.hits = 0
        self.someone_is_waiting = asyncio.Event()
        # Set on the second count: the held request is still waiting at its first, so only a
        # second request can make it.
        self.a_second_request_is_waiting = asyncio.Event()
        self.release = asyncio.Event()

    async def add_hit(self, *, key: str, window_start: UtcDatetime, window: timedelta) -> WindowCounts:
        self.hits += 1
        self.someone_is_waiting.set()
        if self.hits == 2:
            self.a_second_request_is_waiting.set()
        await self.release.wait()
        return WindowCounts(current=1, previous=0)

    async def remove_hit(self, *, key: str, window_start: UtcDatetime) -> None:
        return None

    async def clear(self, *, key: str) -> None:
        return None


def _make_app(store: _HeldStore, *, overload_guard_enabled: bool) -> FastAPI:
    """The real entrypoint, with room for one request in flight and the held store."""
    provider = Provider()
    provider.provide(lambda: store, provides=RateLimitStore, scope=Scope.APP)
    return make_app_with_public_api(
        provider,
        app_settings=AppSettings(DEBUG_MODE=False),
        rate_limit_settings=RateLimitSettings(MAX_REQUESTS_IN_FLIGHT=1, OVERLOAD_GUARD_ENABLED=overload_guard_enabled),
    )


@asynccontextmanager
async def _one_request_held(
    store: _HeldStore, *, overload_guard_enabled: bool = True
) -> AsyncIterator[httpx2.AsyncClient]:
    """
    Starts the app as uvicorn does (its lifespan), sends one request that the store holds, and
    yields a client while the process is full; on leaving, lets the held request finish.
    """
    app = _make_app(store, overload_guard_enabled=overload_guard_enabled)
    async with (
        asgi_lifespan.LifespanManager(app, startup_timeout=_STARTUP_TIMEOUT_S),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app, client=(ALICE, 51000)), base_url="http://test"
        ) as client,
    ):
        held = asyncio.create_task(client.get(PRIVATE_ROUTE))
        try:
            async with asyncio.timeout(_WAIT_S):
                await store.someone_is_waiting.wait()
            yield client
        finally:
            store.release.set()
            held_response = await held
        assert held_response.status_code == 200


async def test_a_request_past_the_limit_gets_503_in_the_apps_shape_on_the_private_app() -> None:
    # The held request is inside the request limits, so they count as work in flight (Decision 41),
    # and the 503 costs no count: the store was asked once, by the held request alone. The answer
    # comes straight away; a request that queued behind the held one would time out here instead.
    store = _HeldStore()

    async with _one_request_held(store) as client:
        async with asyncio.timeout(_WAIT_S):
            response = await client.get(PRIVATE_ROUTE)
        hits_while_full = store.hits

    assert response.status_code == 503
    assert response.headers["Retry-After"] == "1"
    assert response.json() == _SERVICE_UNAVAILABLE_BODY
    assert hits_while_full == 1


async def test_a_request_past_the_limit_gets_503_in_the_apps_shape_on_the_public_api() -> None:
    # /public is mounted inside the private app, and the guard sits on the outer app, so one
    # process's limit covers both.
    store = _HeldStore()

    async with _one_request_held(store) as client:
        async with asyncio.timeout(_WAIT_S):
            response = await client.get("/public/openapi.json")

    assert response.status_code == 503
    assert response.json() == _SERVICE_UNAVAILABLE_BODY


async def test_switched_off_a_request_past_the_limit_goes_in_instead_of_getting_503() -> None:
    # RATE_LIMIT_OVERLOAD_GUARD_ENABLED=false (docs/plans/17-security.md, Decision 55): the guard
    # isn't added at all, so with the one place taken, a second request still goes in. It reaches
    # the store (its second count) rather than being turned away, then both finish normally.
    store = _HeldStore()

    async with _one_request_held(store, overload_guard_enabled=False) as client:
        second = asyncio.create_task(client.get(PRIVATE_ROUTE))
        # With the guard on, the second request would get its 503 without a count, and this wait
        # would time out.
        async with asyncio.timeout(_WAIT_S):
            await store.a_second_request_is_waiting.wait()
        store.release.set()
        response = await second

    assert response.status_code == 200


@pytest.mark.parametrize("probe", ["/livez/", "/healthz/"])
async def test_the_health_probes_get_through_a_full_process(probe: str) -> None:
    # Decision 42: the real probes, /healthz/ with its real database check, answer 200 while the
    # process is full.
    store = _HeldStore()

    async with _one_request_held(store) as client:
        async with asyncio.timeout(_WAIT_S):
            response = await client.get(probe)

    assert response.status_code == 200
