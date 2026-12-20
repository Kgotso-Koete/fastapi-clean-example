"""
The CSRF check (docs/plans/17-security.md, Step 2c; Decisions 6, 54 to 57; SEC.D2.AT.J1.A2).

A browser sends this app's cookies with every request to it, including one another site's page
starts (a hidden form, a script), so the session cookie alone can't tell the user's own requests
from forged ones. This middleware refuses, with 403, any request that changes something (POST,
PUT, PATCH, DELETE) unless it carries the CSRF token in the `X-CSRF-Token` header, repeating the
token cookie exactly, signed by this server for this session. Another site can make the browser
send the cookie, but it can't read the token to put it in the header. The refused request never
reaches its route, so nothing changes.

It also swaps the token when a session starts or ends: a response that logs someone in or out
carries a fresh token, tied to the new state, in the cookie and in its own `X-CSRF-Token` header.
So a token from before login (perhaps planted by another site, to log the user in as the attacker)
stops working at login.

Skipped:
- requests that only read (GET, HEAD, OPTIONS, TRACE);
- the public API under /public, whose API key travels in a header a browser never adds on its own;
- everything, while CSRF_ENABLED=false (Decision 55), which production refuses.

Where it sits: in make_app, just outside the session cookie's middleware (AuthCookieMiddleware),
so it sees the session cookie a response sets or deletes. Delete this file and its line in
make_app, and the app is as it was.
"""

from typing import Final

from fastapi_error_map import structured
from starlette import status
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.base.inbound.http.csrf.protection import CSRF_HEADER, SAFE_METHODS, CsrfProtection
from app.base.inbound.http.route_path import route_path

FORBIDDEN_MESSAGE: Final[str] = "Missing or invalid CSRF token."

# {"code": "HTTP_403_FORBIDDEN", "message": FORBIDDEN_MESSAGE}, the app's usual error shape, built
# the way the routers' errors are (a client error's message is the exception's own text, as the
# 413 body in body_size_limit_middleware.py is).
_FORBIDDEN_BODY: Final = structured()(status.HTTP_403_FORBIDDEN)(Exception(FORBIDDEN_MESSAGE))

_PUBLIC_API_PREFIX: Final[str] = "/public"


class CsrfMiddleware:
    """A pure ASGI middleware: no token, no change; and a fresh token whenever a session changes."""

    def __init__(self, app: ASGIApp, *, protection: CsrfProtection, enabled: bool) -> None:
        self.app = app
        self._protection = protection
        self._enabled = enabled

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self._enabled:
            await self.app(scope, receive, send)
            return

        # Request only reads the headers and cookies here; it doesn't touch the body.
        request = Request(scope)
        needs_token = scope["method"] not in SAFE_METHODS and not _is_public_api(scope)
        if needs_token and not self._protection.accepts(request.cookies, request.headers.get(CSRF_HEADER)):
            response = JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content=_FORBIDDEN_BODY)
            await response(scope, receive, send)
            return

        binding_before = self._protection.binding(request.cookies)

        async def send_with_fresh_token(message: Message) -> None:
            # A response starts with one "http.response.start" message holding its headers; if
            # they start or end a session, a fresh token is added there, before they leave.
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                binding_after = self._protection.binding_after(headers.getlist("set-cookie"), binding_before)
                if binding_after != binding_before:
                    token = self._protection.issue(binding_after)
                    headers.append("set-cookie", self._protection.set_cookie_header(token))
                    headers.append(CSRF_HEADER, token)
            await send(message)

        await self.app(scope, receive, send_with_fresh_token)


def _is_public_api(scope: Scope) -> bool:
    """Whether this request is for the public API mounted at /public, under the app's root path."""
    path = route_path(scope)
    return path == _PUBLIC_API_PREFIX or path.startswith(f"{_PUBLIC_API_PREFIX}/")
