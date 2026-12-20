"""
`/metrics` answers only to whoever holds the metrics token (docs/plans/17-security.md, Step 3f;
Decision 65).

SEC.D3.AT.J1.A5, an abuse case: an attacker wants to read `/metrics` in production, so that they
learn which routes exist, how busy they are and where errors happen. The page lists every route
with its request counts and timings, and the unhandled errors by exception type.

The convention Prometheus supports out of the box: its scrape config sends
`Authorization: Bearer <token>` (`authorization: credentials_file:`), and the app compares the token
with METRICS_TOKEN, in constant time, so its characters can't be guessed one by one from how long a
wrong one takes. Without the right token, `/metrics` answers exactly what a route that doesn't exist
answers, so a caller can't even tell it's there. Every other route is left alone.

These tests build a small FastAPI app with a stand-in `/metrics` route and the middleware in front,
as make_app_with_public_api puts it in front of the real app.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse

from app.base.inbound.http.metrics_token_middleware import MetricsTokenMiddleware

pytestmark = pytest.mark.story("SEC.D3.AT.J1.A5")

_TOKEN = "a-metrics-token-of-thirty-two-characters-or-more"
_METRICS_TEXT = "app_requests_total 42\n"


def _make_app() -> FastAPI:
    """A stand-in app: a `/metrics` route and an ordinary one, with the middleware in front."""
    app = FastAPI()

    @app.get("/metrics")
    async def metrics() -> PlainTextResponse:
        return PlainTextResponse(_METRICS_TEXT)

    @app.get("/ordinary")
    async def ordinary() -> dict[str, str]:
        return {"ok": "yes"}

    app.add_middleware(MetricsTokenMiddleware, token=_TOKEN)
    return app


@asynccontextmanager
async def _client() -> AsyncIterator[httpx2.AsyncClient]:
    app = _make_app()
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_the_right_token_reads_the_metrics() -> None:
    async with _client() as client:
        response = await client.get("/metrics", headers={"Authorization": f"Bearer {_TOKEN}"})

    assert response.status_code == 200
    assert response.text == _METRICS_TEXT


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="no_header"),
        pytest.param({"Authorization": "Bearer a-wrong-token"}, id="wrong_token"),
        pytest.param({"Authorization": _TOKEN}, id="no_bearer_word"),
        pytest.param({"Authorization": f"Basic {_TOKEN}"}, id="another_scheme"),
        pytest.param({"Authorization": f"Bearer {_TOKEN}x"}, id="token_with_more_after_it"),
    ],
)
async def test_without_the_right_token_metrics_looks_like_a_route_that_doesnt_exist(headers: dict[str, str]) -> None:
    async with _client() as client:
        refused = await client.get("/metrics", headers=headers)
        unknown = await client.get("/no-such-route")

    # The same answer as for a route nobody wrote: a caller can't tell /metrics is there.
    assert refused.status_code == unknown.status_code == 404
    assert refused.json() == unknown.json()
    assert _METRICS_TEXT not in refused.text


async def test_every_other_route_is_left_alone() -> None:
    async with _client() as client:
        response = await client.get("/ordinary")

    assert response.status_code == 200
    assert response.json() == {"ok": "yes"}


async def test_behind_a_root_path_metrics_is_still_guarded() -> None:
    # Behind a proxy that serves the app under APP_ROOT_PATH, /metrics arrives as /api/metrics; the
    # prefix is taken off before the path is compared (route_path), as for the health probes.
    app = _make_app()
    transport = httpx2.ASGITransport(app=app, root_path="/api")
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
        refused = await client.get("/api/metrics")

    assert refused.status_code == 404
