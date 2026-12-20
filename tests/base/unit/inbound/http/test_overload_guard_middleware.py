"""
The overload guard (docs/plans/17-security.md, Step 1i; Decisions 5, 41 to 43; SEC.D1.AT.J2.A3).

In nginx terms, the middleware is `limit_conn`: each server process works on at most so many
requests at once (requests "in flight"); a request that arrives while it's full gets 503 Service
Unavailable straight away, with `Retry-After: 1`, instead of waiting in a queue behind the others.
A queue is what turns a busy server into one that answers nobody: every waiting request holds
memory and a connection, and by the time it's served its caller has often given up.

These tests build a small FastAPI app whose /slow/ route waits until the test lets it finish, so a
test can hold requests in flight on purpose, and the middleware in front of it, as
make_app_with_public_api puts it in front of the real app. The limit is tiny (2) so a test needs
only two held requests to fill the process.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
import pytest
from fastapi import FastAPI

from app.base.inbound.http.overload_guard_middleware import OverloadGuardMiddleware

pytestmark = pytest.mark.story("SEC.D1.AT.J2.A3")

_LIMIT = 2

# A held request that never got in would hang the test for ever; this turns that into a failure.
_WAIT_S = 5

# Every overload 503 looks like this, the same body as the login's 503 when its store is down.
_SERVICE_UNAVAILABLE_BODY = {
    "code": "HTTP_503_SERVICE_UNAVAILABLE",
    "message": "Service temporarily unavailable. Please try again later.",
}


class _App:
    """The test app, with a tally of the requests waiting in /slow/ and of /fast/'s runs."""

    def __init__(self) -> None:
        self.fast_runs = 0
        self.in_slow_route = 0
        self._changed = asyncio.Condition()
        self._release = asyncio.Event()
        self.app = FastAPI()

        @self.app.get("/slow/")
        async def slow() -> str:
            # Says it has arrived, then waits for the test to let it finish.
            async with self._changed:
                self.in_slow_route += 1
                self._changed.notify_all()
            await self._release.wait()
            return "OK"

        @self.app.get("/fast/")
        async def fast() -> str:
            self.fast_runs += 1
            return "OK"

        @self.app.get("/fails/")
        async def fails() -> None:
            raise RuntimeError("a route that breaks")

        @self.app.get("/livez/")
        async def livez() -> str:
            return "OK"

        @self.app.get("/healthz/")
        async def healthz() -> str:
            return "OK"

        # Added last, so it runs first, as in make_app_with_public_api.
        self.app.add_middleware(OverloadGuardMiddleware, max_requests_in_flight=_LIMIT)

    @asynccontextmanager
    async def client(self) -> AsyncIterator[httpx2.AsyncClient]:
        # raise_app_exceptions=False: a route that breaks comes back as a 500, as it would from
        # uvicorn, rather than raising inside the test.
        transport = httpx2.ASGITransport(app=self.app, raise_app_exceptions=False)
        async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client

    @asynccontextmanager
    async def holding(self, client: httpx2.AsyncClient, count: int) -> AsyncIterator[None]:
        """
        Sends `count` requests to /slow/ and waits until every one is inside the route, so the
        process has exactly `count` requests in flight; on leaving, lets them finish.
        """
        held = [asyncio.create_task(client.get("/slow/")) for _ in range(count)]
        try:
            async with asyncio.timeout(_WAIT_S), self._changed:
                await self._changed.wait_for(lambda: self.in_slow_route == count)
            yield
        finally:
            self._release.set()
            responses = await asyncio.gather(*held)
        assert [response.status_code for response in responses] == [200] * count


async def test_a_request_under_the_limit_gets_through() -> None:
    sut = _App()

    async with sut.client() as client, sut.holding(client, _LIMIT - 1):
        response = await client.get("/fast/")

    assert response.status_code == 200
    assert sut.fast_runs == 1


async def test_a_request_past_the_limit_gets_503_in_the_apps_shape_straight_away() -> None:
    # The process is full: the next request is turned away at once, while the held ones are still
    # running, with a Retry-After of one second (Decision 43), and its route never runs. If it
    # waited in a queue instead, this test would time out.
    sut = _App()

    async with sut.client() as client, sut.holding(client, _LIMIT):
        async with asyncio.timeout(_WAIT_S):
            response = await client.get("/fast/")

    assert response.status_code == 503
    assert response.headers["Content-Type"] == "application/json"
    assert response.headers["Retry-After"] == "1"
    assert response.json() == _SERVICE_UNAVAILABLE_BODY
    assert sut.fast_runs == 0


async def test_room_frees_up_once_the_held_requests_finish() -> None:
    sut = _App()

    async with sut.client() as client:
        async with sut.holding(client, _LIMIT):
            pass
        response = await client.get("/fast/")

    assert response.status_code == 200


async def test_a_request_that_breaks_still_frees_its_room() -> None:
    # A route that raises must still give its place back, or a few errors would fill the process
    # for good and every later request would get 503.
    sut = _App()

    async with sut.client() as client:
        broken = [await client.get("/fails/") for _ in range(_LIMIT)]
        response = await client.get("/fast/")

    assert [r.status_code for r in broken] == [500] * _LIMIT
    assert response.status_code == 200


@pytest.mark.parametrize("probe", ["/livez/", "/healthz/"])
async def test_the_health_probes_get_through_even_when_the_process_is_full(probe: str) -> None:
    # Decision 42: a busy process isn't a sick one. A probe answered with 503 could get the
    # container restarted, or pulled from the load balancer, in the middle of a flood.
    sut = _App()

    async with sut.client() as client, sut.holding(client, _LIMIT):
        response = await client.get(probe)

    assert response.status_code == 200
