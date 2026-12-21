"""
The request body size limit (docs/plans/17-security.md, Step 1h; Decision 40; SEC.D1.AT.J2.A2).

In nginx terms, the middleware is `client_max_body_size`: a request whose body is bigger than the
limit gets 413 Content Too Large before the app reads it all into memory, so an attacker can't
exhaust the server's memory by sending huge bodies.

Starlette's own RequestBodyLimitMiddleware does the refusing; ours wraps it only to give its 413
the app's usual error shape, {"code", "message"}, which Starlette's doesn't (plain text when the
size is declared, FastAPI's {"detail"} when the body comes in chunks).

These tests build a small FastAPI app with two routes, one that reads a JSON body (as every real
route with a body does) and one that ignores any body, and the middleware in front of it, as
make_app_with_public_api puts it in front of the real app. The limit is tiny (64 bytes) so the
bodies stay readable.
"""

from collections.abc import AsyncIterator

import httpx2
import pytest
from fastapi import FastAPI

from app.base.inbound.http.body_size_limit_middleware import BodySizeLimitMiddleware

pytestmark = pytest.mark.story("SEC.D1.AT.J2.A2")

_LIMIT = 64

# Every 413 looks like this, however the body was sent, like every other error the app answers.
_CONTENT_TOO_LARGE_BODY = {
    "code": "HTTP_413_CONTENT_TOO_LARGE",
    "message": "Request body is too large.",
}


def _json_body(size: int) -> bytes:
    """A JSON object of exactly `size` bytes: {"text":"xxx...x"}, 11 bytes plus the x's."""
    return b'{"text":"' + b"x" * (size - 11) + b'"}'


async def _in_chunks(body: bytes) -> AsyncIterator[bytes]:
    """
    The body in two pieces, so the client sends it chunked, with no Content-Length header: the
    way an attacker hides a body's size, so it can only be found by counting the bytes.
    """
    middle = len(body) // 2
    yield body[:middle]
    yield body[middle:]


class _App:
    """The test app and a tally of how often its body-reading route ran."""

    def __init__(self) -> None:
        self.reads_body_runs = 0
        self.app = FastAPI()

        @self.app.post("/reads-body/")
        async def reads_body(payload: dict[str, str]) -> dict[str, int]:
            self.reads_body_runs += 1
            return {"received": len(payload["text"])}

        @self.app.post("/ignores-body/")
        async def ignores_body() -> str:
            return "OK"

        # Added last, so it runs first, as in make_app_with_public_api.
        self.app.add_middleware(BodySizeLimitMiddleware, max_body_size=_LIMIT)

    async def post(self, path: str, content: bytes | AsyncIterator[bytes]) -> httpx2.Response:
        async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=self.app), base_url="http://test") as client:
            return await client.post(path, content=content, headers={"Content-Type": "application/json"})


async def test_a_body_under_the_limit_gets_through() -> None:
    sut = _App()

    response = await sut.post("/reads-body/", _json_body(_LIMIT - 1))

    assert response.status_code == 200
    assert response.json() == {"received": _LIMIT - 12}


async def test_a_body_exactly_at_the_limit_gets_through() -> None:
    # The limit is the largest body allowed, not the first one refused.
    sut = _App()

    response = await sut.post("/reads-body/", _json_body(_LIMIT))

    assert response.status_code == 200


async def test_a_declared_body_over_the_limit_gets_413_in_the_apps_shape_and_never_reaches_its_route() -> None:
    # The client says up front how big the body is (Content-Length, as curl does); it's refused on
    # that number, before a byte of it is read.
    sut = _App()

    response = await sut.post("/reads-body/", _json_body(_LIMIT + 1))

    assert response.status_code == 413
    assert response.headers["Content-Type"] == "application/json"
    assert response.json() == _CONTENT_TOO_LARGE_BODY
    assert sut.reads_body_runs == 0


async def test_a_chunked_body_over_the_limit_gets_413_in_the_apps_shape_and_never_reaches_its_route() -> None:
    # No Content-Length: the bytes are counted as they arrive, and the request is refused as soon
    # as the count passes the limit.
    sut = _App()

    response = await sut.post("/reads-body/", _in_chunks(_json_body(_LIMIT + 1)))

    assert response.status_code == 413
    assert response.json() == _CONTENT_TOO_LARGE_BODY
    assert sut.reads_body_runs == 0


async def test_a_body_over_the_limit_gets_413_in_the_apps_shape_even_where_the_route_ignores_it() -> None:
    # A declared size over the limit is refused even on a route that never reads a body, so no
    # route is a way round the limit.
    sut = _App()

    response = await sut.post("/ignores-body/", _json_body(_LIMIT + 1))

    assert response.status_code == 413
    assert response.json() == _CONTENT_TOO_LARGE_BODY
