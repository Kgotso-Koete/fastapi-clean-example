"""
A crash answers the same fixed JSON 500 on the private app and the public API (docs/plans/17-security.md,
Step 3b; SEC.D3.AT.J1.A2).

SEC.D3.AT.J1.A2, an abuse case: an attacker wants to read exception text in a 500 response, so that
they learn the code and libraries to aim at. Every 500 is a fixed message, with no exception text,
class or trace, and the full error goes to the log instead.

The private and public APIs keep perfect parity in their JSON responses (the human maintainer,
2026-12-07): if their errors differ, issues are harder to diagnose. The public API is its own app,
mounted inside the private one at /public, so before Step 3b a crash there answered with
Starlette's plain-text "Internal Server Error", and the outer catch-all then tried to send a second
response, which a real server refuses and logs as a second traceback.

These tests build make_app_with_public_api, the app docker-entrypoint.sh starts, and add a route
that always crashes to each app: a stand-in for "some genuine bug". Every request is counted by the
request limits in the real Postgres table, so each test starts with every table emptied.
"""

from collections.abc import AsyncIterator

import asgi_lifespan
import httpx2
import pytest
from fastapi import FastAPI
from starlette.routing import Mount

from app.base.main.config.settings import AlertSettings, AppSettings
from app.base.main.run_public_api import make_app_with_public_api

pytestmark = [pytest.mark.usefixtures("it_db_clean"), pytest.mark.story("SEC.D3.AT.J1.A2")]

_STARTUP_TIMEOUT_S = 30
_CRASH_PATH = "/crash-for-tests/"
_SECRET_DETAIL = "secret detail the client must never see"
_FIXED_500_BODY = {"code": "HTTP_500_INTERNAL_SERVER_ERROR", "message": "Internal server error"}


def _make_app_with_crashing_routes() -> FastAPI:
    """The real entrypoint, with a crashing route on the private app and one on the public API."""
    # Alerts off: these tests are about the response and the log, not the email.
    app = make_app_with_public_api(
        app_settings=AppSettings(DEBUG_MODE=False),
        alert_settings=AlertSettings(ENABLED=False),
    )

    @app.get(_CRASH_PATH, include_in_schema=False)
    async def crash_in_the_private_app() -> None:
        raise ValueError(_SECRET_DETAIL)

    # The public API is the app mounted at /public.
    [mount] = [route for route in app.routes if isinstance(route, Mount) and route.path == "/public"]
    public_app = mount.app
    assert isinstance(public_app, FastAPI)

    @public_app.get(_CRASH_PATH, include_in_schema=False)
    async def crash_in_the_public_api() -> None:
        raise ValueError(_SECRET_DETAIL)

    return app


@pytest.fixture
async def crashing_client() -> AsyncIterator[httpx2.AsyncClient]:
    """
    Starts the app as uvicorn does (its lifespan), with a client in front. A fixture, not a helper
    called in the test: building the app sets up logging, which replaces the root logger's
    handlers, and pytest's log capture (caplog) is put in place only after the fixtures, so it
    survives only when the app is built here.
    """
    app = _make_app_with_crashing_routes()
    async with (
        asgi_lifespan.LifespanManager(app, startup_timeout=_STARTUP_TIMEOUT_S),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


async def test_a_crash_answers_the_same_fixed_json_500_on_both_apis(crashing_client: httpx2.AsyncClient) -> None:
    private = await crashing_client.get(_CRASH_PATH)
    public = await crashing_client.get(f"/public{_CRASH_PATH}")

    assert private.status_code == public.status_code == 500
    assert private.json() == public.json() == _FIXED_500_BODY
    assert _SECRET_DETAIL not in public.text


async def test_a_crash_in_the_public_api_is_logged_once_with_its_traceback(
    crashing_client: httpx2.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    # Once, not twice: the error reaches whoever investigates, without a second, misleading copy.
    await crashing_client.get(f"/public{_CRASH_PATH}")

    [record] = [record for record in caplog.records if record.getMessage() == "Unhandled exception"]
    assert record.exc_info is not None
    assert isinstance(record.exc_info[1], ValueError)
