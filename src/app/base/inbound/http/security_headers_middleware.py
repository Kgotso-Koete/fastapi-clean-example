"""
The security headers (docs/plans/17-security.md, Step 2d; SEC.D2.AT.J1.A3, and HSTS from
SEC.D2.AT.J1.A1).

In nginx terms, this is a block of `add_header` lines on the whole server: every response, from
the private app and from /public alike, errors included, leaves with headers that tell the
browser how to treat it (OWASP HTTP Headers and REST Security cheat sheets):
- `X-Content-Type-Options: nosniff`: believe the Content-Type, so a JSON body is never guessed to
  be a page or a script.
- `X-Frame-Options: DENY` and the CSP's `frame-ancestors 'none'`: no other site may show this app
  inside a frame on its own page, so nobody can lay a fake page over it and trick clicks
  (clickjacking). The first is for old browsers, the second for new ones.
- `Content-Security-Policy: default-src 'none'`: if a browser ever renders an API response as a
  page, it may load and run nothing at all.
- `Referrer-Policy: no-referrer`: a link followed from here doesn't tell the next site where it
  came from.
- `Cache-Control: no-store`: browsers and proxies keep no copy of a response, which may hold
  personal information, on a shared computer or in a proxy's cache.
- `Strict-Transport-Security`, only when `hsts` is on (production): once a browser has seen it,
  it uses HTTPS for this host, and its subdomains, for two years, even if someone types
  `http://`. Never `preload`, which can't easily be undone. Development runs on plain
  http://localhost, where HSTS would lock the browser out of it.

No `X-XSS-Protection`: OWASP now advises against it, as the old browser filter it switched on
could itself be abused.

Two exceptions:
- The documentation pages (Swagger UI and ReDoc, on both apps) load their scripts and styles from
  a CDN, so `default-src 'none'` would leave them blank. They get only `frame-ancestors 'none'`:
  still never framed.
- A header a route sets itself is left exactly as the route set it; only missing ones are added.

Where it sits: last added in make_app_with_public_api, so it runs first and wraps everything after
it, the overload guard's 503, the request limits' 429 and the body limit's 413 included. An
unhandled error becomes a 500 inside the app (GlobalExceptionMiddleware), so that passes through
here too. Delete this file and its line in make_app_with_public_api, and the app is as it was.
"""

from typing import Final

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.base.inbound.http.route_path import route_path

# What an API response may load if a browser ever renders it: nothing, and it may not be framed.
_API_CSP: Final[str] = "default-src 'none'; frame-ancestors 'none'"

# The documentation pages load from a CDN, so only framing is forbidden.
_DOCS_CSP: Final[str] = "frame-ancestors 'none'"

# Two years, the value OWASP's HSTS cheat sheet uses, and every subdomain.
_HSTS: Final[str] = "max-age=63072000; includeSubDomains"

# Every page Swagger UI and ReDoc serve: FastAPI's /docs, its OAuth2 redirect page and /redoc, on
# the private app and on the public API mounted at /public. The private app serves its own only in
# development; the public API serves them in every environment.
_DOCS_PAGES: Final[frozenset[str]] = frozenset(
    {
        "/docs",
        "/docs/oauth2-redirect",
        "/redoc",
        "/public/docs",
        "/public/docs/oauth2-redirect",
        "/public/redoc",
    }
)


def _default_headers(*, csp: str, hsts: bool) -> tuple[tuple[str, str], ...]:
    """The headers to add when the response doesn't already have them, in the order they're added."""
    headers: tuple[tuple[str, str], ...] = (
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"),
        ("Content-Security-Policy", csp),
        ("Referrer-Policy", "no-referrer"),
        ("Cache-Control", "no-store"),
    )
    if hsts:
        headers += (("Strict-Transport-Security", _HSTS),)
    return headers


class SecurityHeadersMiddleware:
    """A pure ASGI middleware that adds the security headers a response doesn't already have."""

    def __init__(self, app: ASGIApp, *, hsts: bool) -> None:
        self.app = app
        # Worked out once, when the app is built, rather than on every request.
        self._api_headers = _default_headers(csp=_API_CSP, hsts=hsts)
        self._docs_headers = _default_headers(csp=_DOCS_CSP, hsts=hsts)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Only HTTP responses carry headers; the lifespan messages pass straight through.
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        defaults = self._docs_headers if route_path(scope) in _DOCS_PAGES else self._api_headers

        async def send_with_security_headers(message: Message) -> None:
            # A response starts with one "http.response.start" message holding its status and
            # headers; the body follows in later messages. The headers are filled in there, just
            # before they leave.
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in defaults:
                    # Header names are compared without regard to case, so a route's own
                    # "cache-control" counts as Cache-Control.
                    if name not in headers:
                        headers.append(name, value)
            await send(message)

        await self.app(scope, receive, send_with_security_headers)
