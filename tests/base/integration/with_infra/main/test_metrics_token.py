"""
`/metrics` on the real entrypoint answers only to whoever holds METRICS_TOKEN
(docs/plans/17-security.md, Step 3f; Decision 65).

SEC.D3.AT.J1.A5, an abuse case: an attacker wants to read `/metrics` in production, so that they
learn which routes exist, how busy they are and where errors happen. With a token set, a request
without `Authorization: Bearer <token>` gets exactly what a route that doesn't exist gets; the
monitoring system, which sends it, reads the metrics. With no token, as on a laptop, `/metrics`
stays open for the local Prometheus; production refuses to start that way (production_safety.py).

These tests build make_app_with_public_api, the app docker-entrypoint.sh starts. Every request is
counted by the request limits in the real Postgres table, so each test starts with every table
emptied.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asgi_lifespan
import httpx2
import pytest

from app.base.main.config.settings import AppSettings, MetricsSettings
from app.base.main.run_public_api import make_app_with_public_api

pytestmark = [pytest.mark.usefixtures("it_db_clean"), pytest.mark.story("SEC.D3.AT.J1.A5")]

_STARTUP_TIMEOUT_S = 30
_TOKEN = "a-metrics-token-of-thirty-two-characters-or-more"


@asynccontextmanager
async def _client(metrics_token: str) -> AsyncIterator[httpx2.AsyncClient]:
    """The real entrypoint with METRICS_TOKEN set to `metrics_token`, started as uvicorn starts it."""
    app = make_app_with_public_api(
        app_settings=AppSettings(DEBUG_MODE=False), metrics_settings=MetricsSettings(TOKEN=metrics_token)
    )
    async with (
        asgi_lifespan.LifespanManager(app, startup_timeout=_STARTUP_TIMEOUT_S),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


async def test_with_a_token_metrics_looks_like_a_missing_route_to_anyone_without_it() -> None:
    async with _client(_TOKEN) as client:
        refused = await client.get("/metrics")
        wrong = await client.get("/metrics", headers={"Authorization": "Bearer a-wrong-token"})
        unknown = await client.get("/no-such-route")

    assert refused.status_code == wrong.status_code == unknown.status_code == 404
    assert refused.json() == wrong.json() == unknown.json()


async def test_with_a_token_the_monitoring_system_reads_the_metrics() -> None:
    async with _client(_TOKEN) as client:
        response = await client.get("/metrics", headers={"Authorization": f"Bearer {_TOKEN}"})

    assert response.status_code == 200
    # Prometheus's text format, with the app's own unhandled-exception counter among the metrics.
    assert "app_unhandled_exceptions_total" in response.text


async def test_without_a_token_metrics_stays_open_as_on_a_laptop() -> None:
    async with _client("") as client:
        response = await client.get("/metrics")

    assert response.status_code == 200
