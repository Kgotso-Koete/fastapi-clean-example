"""
The security headers (docs/plans/17-security.md, Step 2d; SEC.D2.AT.J1.A3, and HSTS from
SEC.D2.AT.J1.A1).

In nginx terms, the middleware is a block of `add_header` lines on the whole server: every
response leaves with a few headers that tell the browser how to treat it.
- `X-Content-Type-Options: nosniff`: believe the Content-Type; never guess that JSON is a page or
  a script.
- `X-Frame-Options: DENY`, and the CSP's `frame-ancestors 'none'`: no other site may show this app
  inside a frame of its own page, so nobody can lay a fake page over it and trick clicks
  (clickjacking).
- `Content-Security-Policy: default-src 'none'`: if a browser ever renders an API response as a
  page, it may load and run nothing at all.
- `Referrer-Policy: no-referrer`: links followed from here don't tell the next site where they
  came from.
- `Cache-Control: no-store`: browsers and proxies keep no copy of a response, which may hold
  personal information.
- `Strict-Transport-Security` (HSTS), in production only: once a browser has seen it, it uses
  HTTPS for this host for two years, even if someone types `http://`.

The documentation pages (Swagger UI and ReDoc) load their scripts from a CDN, so `default-src
'none'` would leave them blank: they get only `frame-ancestors 'none'`. A header a route sets
itself is left as the route set it. No `X-XSS-Protection`: OWASP now advises against it.

These tests build a small FastAPI app with the middleware in front, as make_app_with_public_api
puts it in front of the real app, and read the headers back with a client.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse

from app.base.inbound.http.security_headers_middleware import SecurityHeadersMiddleware

pytestmark = pytest.mark.story("SEC.D2.AT.J1.A3")

# The headers every API response must carry, with OWASP's values (HTTP Headers and REST Security
# cheat sheets).
_API_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "cache-control": "no-store",
    "content-security-policy": "default-src 'none'; frame-ancestors 'none'",
}

# Two years, and every subdomain; never `preload`, which can't easily be undone (OWASP HSTS cheat
# sheet).
_HSTS = "max-age=63072000; includeSubDomains"

# Every page Swagger UI and ReDoc serve, on the private app and on the public API mounted at
# /public.
_DOCS_PAGES = [
    "/docs",
    "/docs/oauth2-redirect",
    "/redoc",
    "/public/docs",
    "/public/docs/oauth2-redirect",
    "/public/redoc",
]


def _make_app(*, hsts: bool) -> FastAPI:
    """A stand-in app with an API route, every documentation page, and a route with its own headers."""
    app = FastAPI(docs_url=None, redoc_url=None)

    @app.get("/api/thing/")
    async def thing() -> dict[str, str]:
        return {"thing": "value"}

    @app.get("/broken/")
    async def broken() -> JSONResponse:
        return JSONResponse(status_code=500, content={"code": "HTTP_500_INTERNAL_SERVER_ERROR"})

    @app.get("/own-headers/")
    async def own_headers() -> JSONResponse:
        # A route that decides some headers itself, as a future file download might.
        return JSONResponse(
            content={"thing": "value"},
            headers={"Cache-Control": "max-age=60", "Content-Security-Policy": "default-src 'self'"},
        )

    for path in _DOCS_PAGES:
        app.add_api_route(path, _docs_page, methods=["GET"], response_class=HTMLResponse)

    # Added last, so it runs first, as in make_app_with_public_api.
    app.add_middleware(SecurityHeadersMiddleware, hsts=hsts)
    return app


async def _docs_page() -> str:
    return "<html>documentation</html>"


@asynccontextmanager
async def _client(app: FastAPI, *, root_path: str = "") -> AsyncIterator[httpx2.AsyncClient]:
    transport = httpx2.ASGITransport(app=app, root_path=root_path)
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def test_an_api_response_carries_every_security_header() -> None:
    async with _client(_make_app(hsts=False)) as client:
        response = await client.get("/api/thing/")

    assert response.status_code == 200
    for name, value in _API_HEADERS.items():
        assert response.headers.get(name) == value, name


async def test_an_error_response_carries_every_security_header_too() -> None:
    # A 404 from the router and a 500 from a route: an error body is a response like any other, and
    # a browser could misread it just the same.
    async with _client(_make_app(hsts=False)) as client:
        not_found = await client.get("/no-such-route/")
        broken = await client.get("/broken/")

    assert not_found.status_code == 404
    assert broken.status_code == 500
    for response in (not_found, broken):
        for name, value in _API_HEADERS.items():
            assert response.headers.get(name) == value, name


async def test_no_x_xss_protection_header_is_sent() -> None:
    # OWASP now advises against it: the old browser filter it switched on could itself be abused.
    async with _client(_make_app(hsts=False)) as client:
        response = await client.get("/api/thing/")

    assert "x-xss-protection" not in response.headers


@pytest.mark.parametrize("path", _DOCS_PAGES)
async def test_a_documentation_page_gets_only_frame_ancestors_in_its_csp(path: str) -> None:
    # Swagger UI and ReDoc load scripts and styles from a CDN; `default-src 'none'` would leave
    # them blank. They still can't be framed, and keep every other header.
    async with _client(_make_app(hsts=False)) as client:
        response = await client.get(path)

    assert response.status_code == 200
    assert response.headers.get("content-security-policy") == "frame-ancestors 'none'"
    for name, value in _API_HEADERS.items():
        if name != "content-security-policy":
            assert response.headers.get(name) == value, name


async def test_a_documentation_page_is_recognised_under_the_apps_root_path() -> None:
    # Behind a proxy that serves the app under APP_ROOT_PATH (say /api), the docs arrive as
    # /api/docs; like Starlette's own routing, the prefix is taken off before the path is compared.
    async with _client(_make_app(hsts=False), root_path="/api") as client:
        response = await client.get("/api/docs")

    assert response.status_code == 200
    assert response.headers.get("content-security-policy") == "frame-ancestors 'none'"


async def test_a_header_the_route_sets_itself_is_kept() -> None:
    # The middleware only fills in what's missing, so a route with a good reason to differ (a file
    # a browser may cache, say) isn't overruled. The headers it didn't set are still added.
    async with _client(_make_app(hsts=False)) as client:
        response = await client.get("/own-headers/")

    assert response.headers.get("cache-control") == "max-age=60"
    assert response.headers.get("content-security-policy") == "default-src 'self'"
    assert response.headers.get("x-frame-options") == "DENY"
    # Each header appears once: the route's value isn't sent alongside a second, added one.
    assert response.headers.get_list("cache-control") == ["max-age=60"]


@pytest.mark.story("SEC.D2.AT.J1.A1")
async def test_hsts_is_sent_when_switched_on() -> None:
    # In production (make_app_with_public_api switches it on when ENVIRONMENT=production).
    async with _client(_make_app(hsts=True)) as client:
        response = await client.get("/api/thing/")

    assert response.headers.get("strict-transport-security") == _HSTS


@pytest.mark.story("SEC.D2.AT.J1.A1")
async def test_hsts_is_not_sent_when_switched_off() -> None:
    # In development the app runs on plain http://localhost; HSTS there would make the browser
    # refuse it, and every other app on localhost, until the two years pass.
    async with _client(_make_app(hsts=False)) as client:
        response = await client.get("/api/thing/")

    assert "strict-transport-security" not in response.headers
