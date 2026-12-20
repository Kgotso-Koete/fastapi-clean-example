"""
What every store for the abuse-limit counts must do (docs/plans/17-security.md, Steps 1c and 1k;
Decisions 24 and 49), checked against each real store: the Postgres one (the default) and the Redis
one (RATE_LIMIT_STORE=redis).

RateLimiter (core/common/services/rate_limiter.py) works out the windows and decides; a store only
adds hits, reads two windows' counts back, takes a hit back and forgets a key. If the two stores
ever answered differently, the same limit would be stricter or looser depending on a setting in
.env. So these promises are written once, and every test runs once per store: its name ends in
[postgres] or [redis].

What only one store can show stays in that store's own file: test_sqla_rate_limit_store.py (the
committed-at-once count, expires_at, UNLOGGED, a database that's down) and
test_redis_rate_limit_store.py (the keys in their own box, their expiry, a Redis that's down or
hangs).

The keys below stand in for the hashes RateLimiter passes (Decision 26); no store looks inside them.
"""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.base.core.common.ports.rate_limit_store import RateLimitStore, WindowCounts
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.adapters.redis_rate_limit_store import RedisRateLimitStore
from app.base.outbound.adapters.sqla_rate_limit_store import SqlaRateLimitStore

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


@pytest.fixture
def postgres_store(it_session: AsyncSession, it_sessionmaker: async_sessionmaker[AsyncSession]) -> RateLimitStore:
    # it_session is requested only for its clean-up: it empties every table before the test.
    return SqlaRateLimitStore(session_factory=it_sessionmaker)


@pytest.fixture
def redis_store(it_rate_limit_redis: Redis) -> RateLimitStore:
    # it_rate_limit_redis has already emptied the counts' box before the test.
    return RedisRateLimitStore(client=it_rate_limit_redis)


@pytest.fixture(params=["postgres", "redis"])
def store(request: pytest.FixtureRequest) -> RateLimitStore:
    # Each test below asks for "store" and so runs twice, once with each real store, each on a
    # clean slate.
    built: RateLimitStore = request.getfixturevalue(f"{request.param}_store")
    return built


async def test_a_first_hit_counts_one_with_nothing_before_it(store: RateLimitStore) -> None:
    counts = await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW)

    assert counts == WindowCounts(current=1, previous=0)


async def test_hits_add_up_and_the_previous_window_is_read_back(store: RateLimitStore) -> None:
    for _ in range(3):
        await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW)

    # The next window: its own count starts at 1, and the 3 from 09:00 come back as the previous.
    counts = await store.add_hit(key="key-a", window_start=_ONE_MINUTE_PAST, window=_WINDOW)

    assert counts == WindowCounts(current=1, previous=3)


async def test_each_key_has_its_own_count(store: RateLimitStore) -> None:
    await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW)

    counts = await store.add_hit(key="key-b", window_start=_NINE_O_CLOCK, window=_WINDOW)

    assert counts == WindowCounts(current=1, previous=0)


async def test_clearing_a_key_forgets_all_its_windows_and_nothing_else(store: RateLimitStore) -> None:
    await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW)
    await store.add_hit(key="key-a", window_start=_ONE_MINUTE_PAST, window=_WINDOW)
    await store.add_hit(key="key-b", window_start=_ONE_MINUTE_PAST, window=_WINDOW)

    await store.clear(key="key-a")

    assert await store.add_hit(key="key-a", window_start=_ONE_MINUTE_PAST, window=_WINDOW) == WindowCounts(
        current=1, previous=0
    )
    assert await store.add_hit(key="key-b", window_start=_ONE_MINUTE_PAST, window=_WINDOW) == WindowCounts(
        current=2, previous=0
    )


async def test_removing_a_hit_takes_one_off_that_window(store: RateLimitStore) -> None:
    # Decision 30: a successful login gives back its hit on the per-IP count.
    for _ in range(3):
        await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW)

    await store.remove_hit(key="key-a", window_start=_NINE_O_CLOCK)

    # 3 - 1 = 2, so the next hit counts 3.
    assert await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW) == WindowCounts(
        current=3, previous=0
    )


async def test_removing_a_hit_never_goes_below_zero(store: RateLimitStore) -> None:
    # A window with no hits at all and a window already at zero are both left alone, so a refund
    # can never hand out extra attempts.
    await store.remove_hit(key="key-a", window_start=_NINE_O_CLOCK)
    await store.add_hit(key="key-b", window_start=_NINE_O_CLOCK, window=_WINDOW)
    await store.remove_hit(key="key-b", window_start=_NINE_O_CLOCK)
    await store.remove_hit(key="key-b", window_start=_NINE_O_CLOCK)

    assert await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW) == WindowCounts(
        current=1, previous=0
    )
    assert await store.add_hit(key="key-b", window_start=_NINE_O_CLOCK, window=_WINDOW) == WindowCounts(
        current=1, previous=0
    )


async def test_removing_a_hit_leaves_other_windows_alone(store: RateLimitStore) -> None:
    await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW)
    await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW)

    # A hit in the next window, then taken back: 09:00's two hits are untouched.
    await store.add_hit(key="key-a", window_start=_ONE_MINUTE_PAST, window=_WINDOW)
    await store.remove_hit(key="key-a", window_start=_ONE_MINUTE_PAST)

    assert await store.add_hit(key="key-a", window_start=_ONE_MINUTE_PAST, window=_WINDOW) == WindowCounts(
        current=1, previous=2
    )


async def test_hits_at_the_same_moment_are_each_counted_once(store: RateLimitStore) -> None:
    # Ten requests at once, like a script firing in parallel: each must be counted, and each must
    # get back its own count (1 to 10), so no two read the same number and both slip under a limit.
    results = await asyncio.gather(
        *(store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW) for _ in range(10))
    )

    assert sorted(counts.current for counts in results) == list(range(1, 11))
