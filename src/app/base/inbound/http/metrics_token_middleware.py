"""
`/metrics` answers only to the monitoring system (docs/plans/17-security.md, Step 3f; Decision 65;
SEC.D3.AT.J1.A5).

`/metrics` lists every route with its request counts and timings, and the unhandled errors by
exception type: a map of the app for anyone looking for something to attack. So when a metrics
token is set (METRICS_TOKEN), a request for `/metrics` must carry it as
`Authorization: Bearer <token>`, which Prometheus sends from its scrape config
(`authorization: credentials_file:`). Without it, the answer is exactly what FastAPI gives a route
that doesn't exist, so a caller can't even tell the page is there.

In nginx terms, an `if ($http_authorization != "Bearer ...") { return 404; }` on one location.
It's checked here, in front of the app, rather than by the page itself, so the original metrics
setup (setup_metrics in src/app/base/main/setup.py) stays as it is.
"""

import hmac

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.base.inbound.http.route_path import route_path

_METRICS_PATH = "/metrics"

# FastAPI's own answer for a route that doesn't exist (its HTTPException handler with Starlette's
# 404), so a refused /metrics looks exactly like a missing route.
_NOT_FOUND_STATUS = 404
_NOT_FOUND_BODY = {"detail": "Not Found"}


class MetricsTokenMiddleware:
    """A pure ASGI middleware, like the app's other protections: only `/metrics` is looked at."""

    def __init__(self, app: ASGIApp, *, token: str) -> None:
        self.app = app
        # Compared as bytes, the form hmac.compare_digest needs for text that may not be ASCII.
        self._expected_header = f"Bearer {token}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or route_path(scope) != _METRICS_PATH or self._has_the_token(scope):
            await self.app(scope, receive, send)
            return

        response = JSONResponse(status_code=_NOT_FOUND_STATUS, content=_NOT_FOUND_BODY)
        await response(scope, receive, send)

    def _has_the_token(self, scope: Scope) -> bool:
        # The raw Authorization header, as the client sent it (ASGI headers are lower-case bytes).
        sent = next((value for name, value in scope["headers"] if name == b"authorization"), b"")
        # Constant time: a wrong token takes as long to refuse whichever character is wrong, so its
        # characters can't be guessed one by one from timing.
        return hmac.compare_digest(sent, self._expected_header)
