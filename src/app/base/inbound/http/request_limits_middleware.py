"""
The request limits (docs/plans/17-security.md, Step 1g; SEC.D1.AT.J2.A1 and SEC.D1.AT.J2.A4).

In nginx terms, this is `limit_req` on the whole server: every request is counted against its
caller's IP address, and, when it carries an X-API-Key header, against that key too, each in a
one-minute and a one-hour window (Decision 4). Past any of those limits the request gets 429 Too
Many Requests before any route runs, so a flood costs one count, not one database query per route.

Where it sits (Decision 37): one middleware on the outer app in make_app_with_public_api, after
uvicorn's ProxyHeadersMiddleware, so it sees the real caller (Step 0a) and counts each request
once, on the private app and on /public alike. Only the overload guard runs between them (Decision
41), so a request turned away for overload is never counted. It reads the rate limiter from the web app's
container, so the public API's container needs no rate-limit bindings.

What it leaves alone:
- the two health probes, /livez/ and /healthz/ (Decision 39): Docker, Kubernetes or a load
  balancer asks them every few seconds and reads a 429 as "the app is sick";
- nothing else: /metrics, /docs and /openapi.json are counted like any route.

When the store holding the counts is down, requests get through and a warning is logged (the D1
research, item 7): an outage of the counter mustn't take the whole API down. The login and sign-up
limits fail closed on their own routes, so they stay protected.

Delete this file and its line in make_app_with_public_api, and the app is as it was.
"""

import logging
from dataclasses import dataclass

from dishka import AsyncContainer
from fastapi_error_map import structured
from starlette import status
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.base.core.common.services.rate_limiter import (
    RateLimitDecision,
    RateLimiter,
    RateLimitExceededError,
    RateLimitRule,
)
from app.base.inbound.http.client_ip_bucket import Ipv6PrefixLength, request_client_ip_bucket
from app.base.inbound.http.errors.rules import HTTP_429_TOO_MANY_REQUESTS_RULE
from app.base.inbound.http.health.probes import is_health_probe
from app.base.outbound.adapters.api_key_identity_provider import API_KEY_HEADER_NAME
from app.base.outbound.exceptions import StorageError

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RequestRateLimits:
    """
    The request limits, built from RATE_LIMIT_REQUESTS_* by WebRateLimitProvider: the rules every
    request is counted under per IP address, and the ones it's also counted under per API key.
    Each holds a one-minute and a one-hour rule.
    """

    per_ip: tuple[RateLimitRule, ...]
    per_api_key: tuple[RateLimitRule, ...]


class RequestLimitsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # The health probes are never counted (Decision 39).
        if is_health_probe(request.scope):
            return await call_next(request)

        # The web app's container (Decision 37), which setup_dishka keeps on the app's state. The
        # pieces are built once and shared, so asking for them on every request costs nothing.
        container: AsyncContainer = request.app.state.dishka_container
        rate_limiter = await container.get(RateLimiter)
        limits = await container.get(RequestRateLimits)
        ipv6_prefix_length = await container.get(Ipv6PrefixLength)

        # Who this request counts against: its caller's IP address under every per-IP rule, and its
        # API key's text under every per-key rule. The key is counted whether or not it's real
        # (Decision 38); a made-up key gets a fresh count, but its requests still count per IP.
        # The RateLimiter hashes every key before the store sees it (Decision 26).
        client_ip = request_client_ip_bucket(request, ipv6_prefix_length=ipv6_prefix_length)
        counted = [(rule, client_ip) for rule in limits.per_ip]
        api_key = request.headers.get(API_KEY_HEADER_NAME)
        if api_key:
            counted += [(rule, api_key) for rule in limits.per_api_key]

        # Every rule is counted, even after one refuses: every attempt counts (Decision 23), so a
        # script that keeps going after its 429 keeps itself blocked in every window.
        try:
            decisions = [await rate_limiter.hit(rule, key) for rule, key in counted]
        except StorageError:
            logger.warning("The request limits are off for this request: the rate-limit store can't be reached.")
            return await call_next(request)

        refused = [decision for decision in decisions if not decision.allowed]
        if refused:
            return _too_many_requests(refused)
        return await call_next(request)


# The same response format as the routers' (make_error_aware_router uses structured()), so the
# request limits' 429 looks exactly like the login and sign-up limits' 429.
_render_429 = structured()(status.HTTP_429_TOO_MANY_REQUESTS)


def _too_many_requests(refused: list[RateLimitDecision]) -> Response:
    """
    The 429 every abuse limit answers with. When two windows refuse at once, the longer wait is
    the honest one: waiting a minute wouldn't get past the hour's limit.
    """
    error = RateLimitExceededError(retry_after_seconds=max(decision.retry_after_seconds for decision in refused))
    # The 429 rule's own headers (Retry-After), worked out for this error as the routers do.
    rule_headers = HTTP_429_TOO_MANY_REQUESTS_RULE.headers
    headers = rule_headers(error) if callable(rule_headers) else rule_headers or {}
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content=_render_429(error),
        headers=dict(headers),
    )
