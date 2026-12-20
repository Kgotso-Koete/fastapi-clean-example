"""
The overload guard (docs/plans/17-security.md, Step 1i; SEC.D1.AT.J2.A3; Decisions 5, 41 to 43).

In nginx terms, this is `limit_conn`: one server process works on at most
RATE_LIMIT_MAX_REQUESTS_IN_FLIGHT requests at once (requests "in flight"). A request that arrives
while the process is full gets 503 Service Unavailable straight away, with `Retry-After: 1`,
instead of waiting in a queue. A queue is what turns a busy server into one that answers nobody:
every waiting request holds memory and a database connection, and by the time it's served its
caller has often given up. Turning the extra ones away at once keeps the process answering the
requests it already has, and tells everyone else, in one second, to try again.

Why not uvicorn's `--limit-concurrency`, which also answers 503 (Decision 5): it counts idle
keep-alive connections as well as requests, answers in plain text with no Retry-After, and can't
be proven by the tests, which call the app directly rather than through uvicorn.

Where it sits (Decision 41): on the outer app in make_app_with_public_api, just after uvicorn's
ProxyHeadersMiddleware and before the request limits, so it covers the private app and /public
alike, and a 503 costs nothing: no count written to the rate-limit store. The request limits' own
work is part of what it caps, so a flood can't pile up on the database behind them.

What it leaves alone (Decision 42): the health probes, /livez/ and /healthz/. A busy process isn't
a sick one, and a probe answered with 503 could get the container restarted, or pulled from the
load balancer, in the middle of a flood, which would make the overload worse.

The count needs no lock: a process runs its requests on one event loop, which switches between
them only at an `await`, and none comes between checking the count and changing it. Every middleware
here is built once per process, so the count is the process's own; uvicorn with --workers 4 has
four counts, each with its own limit.

Nothing here belongs in core: how many requests a process can hold is a rule about the server,
with no business decision behind it. Delete this file and its line in make_app_with_public_api,
and the app is as it was.
"""

from typing import Final

from fastapi_error_map import structured
from starlette import status
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.base.inbound.http.errors.rules import SERVICE_UNAVAILABLE_MESSAGE
from app.base.inbound.http.health.probes import is_health_probe

# How long a turned-away client should wait (Decision 43): one second, a fixed value. A process is
# full only until a few requests finish, usually well within a second for this API; Kubernetes'
# own API server answers its limit on requests in flight with the same value.
RETRY_AFTER_SECONDS: Final[int] = 1

# The same body as the app's other 503 (the login's, when the rate-limit store is down), worked
# out once: {"code": "HTTP_503_SERVICE_UNAVAILABLE", "message": SERVICE_UNAVAILABLE_MESSAGE}.
_SERVICE_UNAVAILABLE_BODY: Final = structured(server_message=SERVICE_UNAVAILABLE_MESSAGE)(
    status.HTTP_503_SERVICE_UNAVAILABLE
)(Exception())


class OverloadGuardMiddleware:
    """A pure ASGI middleware: at most `max_requests_in_flight` requests at once, 503 for the rest."""

    def __init__(self, app: ASGIApp, *, max_requests_in_flight: int) -> None:
        self.app = app
        self.max_requests_in_flight = max_requests_in_flight
        self.requests_in_flight = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Only HTTP requests are capped: the lifespan messages, and the health probes (Decision
        # 42), pass straight through, uncounted.
        if scope["type"] != "http" or is_health_probe(scope):
            await self.app(scope, receive, send)
            return

        if self.requests_in_flight >= self.max_requests_in_flight:
            response = JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content=_SERVICE_UNAVAILABLE_BODY,
                headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
            )
            await response(scope, receive, send)
            return

        # The request takes its place, and gives it back however it ends: answered, broken by an
        # error, or abandoned by its client. Without the `finally`, a few errors would fill the
        # process for good and every later request would get 503.
        self.requests_in_flight += 1
        try:
            await self.app(scope, receive, send)
        finally:
            self.requests_in_flight -= 1
