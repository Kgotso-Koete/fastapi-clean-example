"""
The request limits (docs/plans/17-security.md, Step 1g; Decisions 37 to 39).

In nginx terms, the middleware is a `limit_req` on the whole server: every request, on the private
app and on /public alike, is counted against its caller's IP address, and, when it carries an
X-API-Key header, against that key too, in a one-minute and a one-hour window. Past either window's
limit the request gets 429 before any route runs.

These tests build a small FastAPI app with three routes, the two health probes and one ordinary
route, and the middleware in front of it, as make_app_with_public_api puts it in front of the real
app. Counting uses the real RateLimiter over an in-memory store, so the rules tested are the real
ones; only where the counts are kept is a stand-in. The addresses come from the ranges set aside
for documentation (RFC 5737), so none of them belongs to anyone real.
"""

import logging
from datetime import timedelta

import httpx2
import pytest
from dishka import Provider, Scope, make_async_container
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI

from app.base.core.common.services.rate_limiter import RateLimiter, RateLimitRule
from app.base.inbound.http.client_ip_bucket import Ipv6PrefixLength
from app.base.inbound.http.request_limits_middleware import RequestLimitsMiddleware, RequestRateLimits
from app.base.outbound.adapters.api_key_identity_provider import API_KEY_HEADER_NAME
from tests.base.unit.core.common.services.stubs import (
    InMemoryRateLimitStore,
    RateLimitStoreThatIsDown,
    StubRateLimitKeyHasher,
    StubUtcClock,
)

ALICE = "203.0.113.7"  # a caller on the internet
BOB = "198.51.100.9"  # another caller, somewhere else
CAROL = "192.0.2.44"  # a third

ORDINARY_ROUTE = "/anything/"

# The body every abuse limit answers with (RateLimitExceededError through the structured error
# format), the same as the login and sign-up limits' 429: nothing says which limit was hit.
_TOO_MANY_REQUESTS_BODY = {
    "code": "HTTP_429_TOO_MANY_REQUESTS",
    "message": "Too many attempts. Please try again later.",
}

# A limit high enough never to be reached, for the windows a test isn't about.
_UNREACHED = 1000


def _limits(
    *,
    ip_per_minute: int = _UNREACHED,
    ip_per_hour: int = _UNREACHED,
    key_per_minute: int = _UNREACHED,
    key_per_hour: int = _UNREACHED,
) -> RequestRateLimits:
    """The four request limits, small where a test needs to reach one."""
    return RequestRateLimits(
        per_ip=(
            RateLimitRule(name="requests-per-ip-per-minute", limit=ip_per_minute, window=timedelta(minutes=1)),
            RateLimitRule(name="requests-per-ip-per-hour", limit=ip_per_hour, window=timedelta(hours=1)),
        ),
        per_api_key=(
            RateLimitRule(name="requests-per-key-per-minute", limit=key_per_minute, window=timedelta(minutes=1)),
            RateLimitRule(name="requests-per-key-per-hour", limit=key_per_hour, window=timedelta(hours=1)),
        ),
    )


class _App:
    """
    The test app and a tally of how often its ordinary route ran, so a test can prove a refused
    request never reached it.
    """

    def __init__(self, limits: RequestRateLimits, *, store: InMemoryRateLimitStore | None = None, root_path: str = ""):
        self.ordinary_route_runs = 0
        self.app = FastAPI(root_path=root_path)

        @self.app.get("/livez/")
        async def liveness_probe() -> str:
            return "OK"

        @self.app.get("/healthz/")
        async def readiness_probe() -> str:
            return "OK"

        @self.app.get(ORDINARY_ROUTE)
        async def ordinary_route() -> str:
            self.ordinary_route_runs += 1
            return "OK"

        # The middleware reads its pieces from the app's container, as it reads the web app's in
        # production (Decision 37), so the test puts them there.
        provider = Provider(scope=Scope.APP)
        provider.from_context(provides=RateLimiter)
        provider.from_context(provides=RequestRateLimits)
        provider.from_context(provides=Ipv6PrefixLength)
        rate_limiter = RateLimiter(store or InMemoryRateLimitStore(), StubUtcClock(), StubRateLimitKeyHasher())
        container = make_async_container(
            provider,
            context={RateLimiter: rate_limiter, RequestRateLimits: limits, Ipv6PrefixLength: Ipv6PrefixLength(64)},
        )
        setup_dishka(container, self.app)
        # Added last, so it runs first, as in make_app_with_public_api.
        self.app.add_middleware(RequestLimitsMiddleware)

    async def get(
        self, path: str = ORDINARY_ROUTE, *, caller: str = ALICE, api_key: str | None = None
    ) -> httpx2.Response:
        """One GET as if from the machine at `caller` (the connection's own address, as curl from that machine)."""
        headers = {API_KEY_HEADER_NAME: api_key} if api_key is not None else {}
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app, client=(caller, 51000)), base_url="http://test"
        ) as client:
            return await client.get(path, headers=headers)


# --- Per IP address (SEC.D1.AT.J2.A1) ---


@pytest.mark.story("SEC.D1.AT.J2.A1")
async def test_requests_under_the_limits_get_through() -> None:
    sut = _App(_limits(ip_per_minute=2))

    responses = [await sut.get(), await sut.get()]

    assert [response.status_code for response in responses] == [200, 200]
    assert sut.ordinary_route_runs == 2


@pytest.mark.story("SEC.D1.AT.J2.A1")
async def test_past_the_per_minute_limit_a_request_gets_429_and_never_reaches_its_route() -> None:
    sut = _App(_limits(ip_per_minute=2))
    await sut.get()
    await sut.get()

    refused = await sut.get()

    # Told to wait the whole minute, a fixed value, never a countdown, with the same body as every
    # other abuse limit.
    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == "60"
    assert refused.json() == _TOO_MANY_REQUESTS_BODY
    assert sut.ordinary_route_runs == 2


@pytest.mark.story("SEC.D1.AT.J2.A1")
async def test_past_the_per_hour_limit_a_request_gets_429_with_the_hours_retry_after() -> None:
    # A slow, steady flood stays under the minute's limit but not the hour's (Decision 4).
    sut = _App(_limits(ip_per_hour=2))
    await sut.get()
    await sut.get()

    refused = await sut.get()

    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == "3600"


@pytest.mark.story("SEC.D1.AT.J2.A1")
async def test_each_ip_address_has_its_own_count() -> None:
    sut = _App(_limits(ip_per_minute=1))
    await sut.get(caller=ALICE)

    alice_again = await sut.get(caller=ALICE)
    bob = await sut.get(caller=BOB)

    assert alice_again.status_code == 429
    assert bob.status_code == 200


@pytest.mark.story("SEC.D1.AT.J2.A1")
@pytest.mark.parametrize("probe", ["/livez/", "/healthz/"])
async def test_the_health_probes_are_never_counted(probe: str) -> None:
    # Decision 39: Docker, Kubernetes or a load balancer asks a probe every few seconds from one
    # address, and reads a 429 as "the app is sick". So probes are never refused, and take nothing
    # from the caller's count: the ordinary request afterwards still gets through.
    sut = _App(_limits(ip_per_minute=1))

    probes = [await sut.get(probe) for _ in range(3)]
    ordinary = await sut.get()

    assert [response.status_code for response in probes] == [200, 200, 200]
    assert ordinary.status_code == 200


@pytest.mark.story("SEC.D1.AT.J2.A1")
async def test_the_health_probes_are_recognised_behind_a_path_prefix() -> None:
    # APP_ROOT_PATH: behind a proxy that serves the app under /api, the probe arrives as
    # /api/livez/. It is still the probe, so still uncounted.
    sut = _App(_limits(ip_per_minute=1), root_path="/api")

    probes = [await sut.get("/api/livez/") for _ in range(3)]

    assert [response.status_code for response in probes] == [200, 200, 200]


@pytest.mark.story("SEC.D1.AT.J2.A1")
async def test_while_the_store_is_down_requests_get_through_and_a_warning_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Fails open (the plan's D1 research, item 7): an outage of the counter mustn't take the whole
    # API down. The login and sign-up limits fail closed; this general limit is the safety net.
    caplog.set_level(logging.WARNING, logger="app.base.inbound.http.request_limits_middleware")
    sut = _App(_limits(ip_per_minute=1), store=RateLimitStoreThatIsDown())

    responses = [await sut.get(), await sut.get()]

    assert [response.status_code for response in responses] == [200, 200]
    assert any("request limits" in record.getMessage() for record in caplog.records)


# --- Per API key (SEC.D1.AT.J2.A4) ---


@pytest.mark.story("SEC.D1.AT.J2.A4")
async def test_one_api_key_is_limited_across_many_ip_addresses() -> None:
    # Decision 38: the X-API-Key header's text is counted, whichever address it comes from, so
    # spreading one key over many machines doesn't escape the limit.
    sut = _App(_limits(key_per_minute=2))
    await sut.get(caller=ALICE, api_key="key-one")
    await sut.get(caller=BOB, api_key="key-one")

    refused = await sut.get(caller=CAROL, api_key="key-one")

    assert refused.status_code == 429
    assert refused.headers["Retry-After"] == "60"
    assert refused.json() == _TOO_MANY_REQUESTS_BODY


@pytest.mark.story("SEC.D1.AT.J2.A4")
async def test_each_api_key_has_its_own_count() -> None:
    sut = _App(_limits(key_per_minute=1))
    await sut.get(api_key="key-one")

    same_key = await sut.get(api_key="key-one")
    other_key = await sut.get(api_key="key-two")

    assert same_key.status_code == 429
    assert other_key.status_code == 200
