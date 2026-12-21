"""
The Redis store for the abuse-limit counts (docs/plans/17-security.md, Step 1k; Decisions 46, 48 and
51), against the test stack's real Redis.

What every store must do is in test_rate_limit_store_contract.py, run against this store and the
Postgres one alike (Decision 49). What only Redis can show is here:
- where the counts land: one hash per key, `rate_limit:<key>`, in the box REDIS_RATE_LIMIT_DB names,
  holding only this window and the previous one, and expiring two windows after its last hit;
- what happens when Redis is down (it refuses the connection) or hangs (it accepts the connection
  and never answers): StorageError, quickly, never a request that waits forever. That's what lets
  login fail closed with 503 and the request limits fail open (Decisions 7, 36 and 51).

The client in these tests is built by make_rate_limit_redis_client, the same function the app uses,
so its box, timeouts and retry are the real ones.
"""

import asyncio
import inspect
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta

import pytest
from redis.asyncio import Redis

from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.main.config.loader import load_redis_settings
from app.base.main.config.settings import RedisSettings
from app.base.main.ioc.rate_limits import make_rate_limit_redis_client
from app.base.outbound.adapters.redis_rate_limit_store import RedisRateLimitStore
from app.base.outbound.exceptions import StorageError

# The store is where every D1 limit keeps its counts, so these tests prove part of each limit story.
pytestmark = [
    pytest.mark.story("SEC.D1.AT.J1.A1"),
    pytest.mark.story("SEC.D1.AT.J1.A2"),
    pytest.mark.story("SEC.D1.AT.J1.A3"),
    pytest.mark.story("SEC.D1.AT.J2.A1"),
    pytest.mark.story("SEC.D1.AT.J2.A4"),
]

_WINDOW = timedelta(seconds=60)
_NINE_O_CLOCK = UtcDatetime(datetime(2026, 1, 1, 9, 0, tzinfo=UTC))
_ONE_MINUTE_PAST = UtcDatetime(datetime(2026, 1, 1, 9, 1, tzinfo=UTC))
_TWO_MINUTES_PAST = UtcDatetime(datetime(2026, 1, 1, 9, 2, tzinfo=UTC))
# The same three moments as Unix seconds: how the store names each window's field.
_NINE_O_CLOCK_FIELD = b"1767258000"
_ONE_MINUTE_PAST_FIELD = b"1767258060"
_TWO_MINUTES_PAST_FIELD = b"1767258120"


async def _fields(client: Redis, key: str) -> dict[bytes, bytes]:
    """
    Every field of the hash at `key` with its value, as `redis-cli HGETALL <key>` shows them.

    redis-py types hgetall for its sync and async clients at once ("a dict, or something that gives
    a dict when awaited"), so mypy can't tell which this is. On the async client it is always the
    second, and the assert says so: mypy then knows it can be awaited, and the test fails loudly if
    a redis-py upgrade ever changed it.
    """
    reply = client.hgetall(key)
    assert inspect.isawaitable(reply)
    fields: dict[bytes, bytes] = await reply
    return fields


@pytest.fixture
async def store(it_rate_limit_redis: Redis) -> AsyncIterator[RedisRateLimitStore]:
    # The app's own client (Decision 50), on the test stack's Redis. it_rate_limit_redis has
    # emptied the counts' box, and is what each test looks into the box with.
    client = make_rate_limit_redis_client(load_redis_settings(), timeout_seconds=1)
    try:
        yield RedisRateLimitStore(client=client)
    finally:
        await client.aclose()


async def test_the_counts_land_in_their_own_box_as_one_hash_per_key(
    store: RedisRateLimitStore, it_rate_limit_redis: Redis
) -> None:
    # it_rate_limit_redis looks into box REDIS_RATE_LIMIT_DB, so finding the key there proves the
    # app's client writes to that box (Decision 46), never to Celery's 0 or 1.
    await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW)
    await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW)

    assert await it_rate_limit_redis.keys("*") == [b"rate_limit:key-a"]
    # One field per window (its start in Unix seconds), holding that window's hits (Decision 48).
    assert await _fields(it_rate_limit_redis, "rate_limit:key-a") == {_NINE_O_CLOCK_FIELD: b"2"}


async def test_only_this_window_and_the_previous_one_are_kept(
    store: RedisRateLimitStore, it_rate_limit_redis: Redis
) -> None:
    # A caller who keeps going for hours must not grow a hash with a field for every minute: only
    # two windows are ever read, so 09:00 is dropped once 09:02 arrives.
    for window_start in (_NINE_O_CLOCK, _ONE_MINUTE_PAST, _TWO_MINUTES_PAST):
        await store.add_hit(key="key-a", window_start=window_start, window=_WINDOW)

    assert await _fields(it_rate_limit_redis, "rate_limit:key-a") == {
        _ONE_MINUTE_PAST_FIELD: b"1",
        _TWO_MINUTES_PAST_FIELD: b"1",
    }


async def test_each_hash_expires_two_windows_after_its_last_hit(
    store: RedisRateLimitStore, it_rate_limit_redis: Redis
) -> None:
    # Read as "this window" for one window and "the previous one" for one more, then Redis deletes
    # it by itself, so the box needs no clean-up job. Counted from the hit, so 120 seconds for a
    # 60-second window (119 if the clock ticks over between the hit and the TTL read).
    await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW)

    assert 119 <= await it_rate_limit_redis.ttl("rate_limit:key-a") <= 120


_CALLS = [
    pytest.param(lambda store: store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW), id="add_hit"),
    pytest.param(lambda store: store.remove_hit(key="key-a", window_start=_NINE_O_CLOCK), id="remove_hit"),
    pytest.param(lambda store: store.clear(key="key-a"), id="clear"),
]

# Longer than any healthy answer, so a test that hits it has found a store that waits forever.
_NEVER_WAIT_THIS_LONG_S = 5


@pytest.mark.parametrize("call", _CALLS)
async def test_a_redis_that_is_down_gives_a_storage_error(
    call: Callable[[RedisRateLimitStore], Awaitable[object]],
) -> None:
    # Redis is stopped: port 1 on the test container, where nothing listens, so every connection
    # is refused at once, like `redis-cli -p 1 ping`. StorageError is what the login and sign-up
    # routes turn into 503 and the request limits let through (Decisions 7 and 36), as from the
    # Postgres store; never redis-py's own error, which would be a 500.
    client = make_rate_limit_redis_client(RedisSettings(HOST="127.0.0.1", PORT=1), timeout_seconds=1)
    try:
        async with asyncio.timeout(_NEVER_WAIT_THIS_LONG_S):
            with pytest.raises(StorageError):
                await call(RedisRateLimitStore(client=client))
    finally:
        await client.aclose()


@pytest.fixture
async def hung_redis_port() -> AsyncIterator[int]:
    # A Redis that hangs: a server that accepts every connection and never answers a word, like a
    # Redis stuck on a full disk, or a firewall that drops packets instead of refusing them. A
    # refused connection fails at once; this one only fails if the client stops waiting.
    async def never_answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.read()  # until the client gives up and hangs up
        writer.close()

    server = await asyncio.start_server(never_answer, host="127.0.0.1", port=0)
    try:
        yield server.sockets[0].getsockname()[1]
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.parametrize("call", _CALLS)
async def test_a_redis_that_hangs_gives_a_storage_error_within_the_timeout(
    hung_redis_port: int, call: Callable[[RedisRateLimitStore], Awaitable[object]]
) -> None:
    # Decision 51: redis-py waits forever by default, so a hung Redis would hang every login. With
    # RATE_LIMIT_REDIS_TIMEOUT_SECONDS (0.2 here, to keep the test quick) and one immediate retry,
    # the store gives up after two waits of 0.2 seconds. The second limit catches a client that
    # waits forever instead, which would otherwise hang this test.
    timeout_s = 0.2
    client = make_rate_limit_redis_client(
        RedisSettings(HOST="127.0.0.1", PORT=hung_redis_port), timeout_seconds=timeout_s
    )
    started = time.monotonic()
    try:
        async with asyncio.timeout(_NEVER_WAIT_THIS_LONG_S):
            with pytest.raises(StorageError):
                await call(RedisRateLimitStore(client=client))
    finally:
        await client.aclose()

    # Two tries of 0.2 seconds each, with room to spare on a busy test machine, and far below the
    # several seconds redis-py's default retries would take.
    assert time.monotonic() - started < 2 * timeout_s + 1
