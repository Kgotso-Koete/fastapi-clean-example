"""
RATE_LIMIT_STORE picks where every abuse limit keeps its counts (docs/plans/17-security.md, Step 1k;
Decision 50): "postgres", the default, or "redis".

These tests prove the switch on the real programs: the web app as docker-entrypoint.sh starts it
(make_app_with_public_api), and the CLI's container. One wrong login is counted four times: per IP
address by the request limits (a minute and an hour window, Step 1g) and by the login limits per
username and per IP address (Step 1d). All four counts must land in the chosen store, and none in
the other, so a deployment never splits its counts between two places.
"""

from collections.abc import AsyncIterator
from typing import Literal

import asgi_lifespan
import httpx2
import pytest
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.ports.rate_limit_store import RateLimitStore
from app.base.main.cli.container import build_cli_container, close_cli_container
from app.base.main.config.settings import AppSettings, RateLimitSettings
from app.base.main.run_public_api import make_app_with_public_api
from app.base.outbound.adapters.redis_rate_limit_store import RedisRateLimitStore
from tests.base.integration.with_infra.account.constants import LOG_IN_ENDPOINT
from tests.base.integration.with_infra.csrf import follow_csrf_contract
from tests.base.integration.with_infra.one_day_windows import OneDayRequestLimits

pytestmark = [
    pytest.mark.story("SEC.D1.AT.J1.A1"),
    pytest.mark.story("SEC.D1.AT.J1.A2"),
    pytest.mark.story("SEC.D1.AT.J2.A1"),
]

_STARTUP_TIMEOUT_S = 30
# Two request-limit windows per IP address, and the login's per-username and per-IP counts.
_COUNTS_PER_WRONG_LOGIN = 4


async def _one_wrong_login(store: Literal["postgres", "redis"]) -> None:
    """One wrong login, on the real entrypoint, with RATE_LIMIT_STORE set to `store`."""
    # One-day request-limit windows (Decision 63): a minute starting between the CSRF request and the
    # login would put the second request in a new window, a fifth count.
    app = make_app_with_public_api(
        OneDayRequestLimits(),
        app_settings=AppSettings(DEBUG_MODE=False),
        rate_limit_settings=RateLimitSettings(STORE=store),
    )
    async with (
        asgi_lifespan.LifespanManager(app, startup_timeout=_STARTUP_TIMEOUT_S),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as client,
    ):
        # A login needs a CSRF token, as any write does (docs/plans/17-security.md, Step 2c). Fetching
        # it is one more request from the same address, so it adds to the same two request-limit
        # counts and makes no new one.
        await follow_csrf_contract(client)
        # A well-formed login for a username nobody has, as in test_log_in_rate_limits.py: it
        # passes the input checks and fails the password check, so it's counted as a failed login.
        response = await client.post(
            LOG_IN_ENDPOINT, json={"identifier": "peter-parker", "password": "Wrong-Password-1"}
        )
    assert response.status_code == 401


async def _rows_in_postgres(session: AsyncSession) -> int:
    rows: int = await session.scalar(text("SELECT count(*) FROM rate_limit_buckets"))
    return rows


async def test_with_the_redis_store_every_count_is_in_redis_and_none_in_postgres(
    it_session: AsyncSession, it_rate_limit_redis: Redis
) -> None:
    # it_session has emptied the tables and it_rate_limit_redis the counts' box.
    await _one_wrong_login("redis")

    assert len(await it_rate_limit_redis.keys("rate_limit:*")) == _COUNTS_PER_WRONG_LOGIN
    assert await _rows_in_postgres(it_session) == 0


async def test_with_the_default_postgres_store_every_count_is_in_postgres_and_none_in_redis(
    it_session: AsyncSession, it_rate_limit_redis: Redis
) -> None:
    # The default, as before Step 1k: Redis is never touched, even when it's running.
    await _one_wrong_login("postgres")

    assert await _rows_in_postgres(it_session) == _COUNTS_PER_WRONG_LOGIN
    assert await it_rate_limit_redis.keys("*") == []


@pytest.fixture
async def cli_container_with_the_redis_store(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[RateLimitStore]:
    # The CLI reads its settings from the environment, as `docker compose exec app cli ...` does.
    monkeypatch.setenv("RATE_LIMIT_STORE", "redis")
    container = build_cli_container(username="placeholder-user", password="placeholder-password")
    try:
        store: RateLimitStore = await container.get(RateLimitStore)
        yield store
    finally:
        # Closing the container closes the Redis client too (Decision 50).
        await close_cli_container()


async def test_the_cli_follows_the_same_setting(cli_container_with_the_redis_store: RateLimitStore) -> None:
    # The CLI login's limit per username (Step 1e) counts in the same store as the web app's, so a
    # guesser can't move between the two to get a fresh count.
    assert isinstance(cli_container_with_the_redis_store, RedisRateLimitStore)
