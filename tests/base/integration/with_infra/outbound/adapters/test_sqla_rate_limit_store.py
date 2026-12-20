"""
The Postgres store for the abuse-limit counts (docs/plans/17-security.md, Step 1c; Decisions 24, 27
and 28), against a real Postgres.

The store only stores: it adds a hit and reads back two windows' counts, and it forgets a key. Every
rule (the sliding window, the limit) is RateLimiter's and has its own unit tests. What every store
must do, two hits at the same moment both counted included, is in test_rate_limit_store_contract.py
and runs against this store and the Redis one alike (Decision 49). What only Postgres can show is
here: the count is committed straight away on the store's own connection, each row says when it can
be deleted, the table is UNLOGGED, and a database that's down gives StorageError.

The keys below stand in for the hashes RateLimiter passes (Decision 26); the store never looks
inside them.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.adapters.sqla_rate_limit_store import SqlaRateLimitStore
from app.base.outbound.exceptions import StorageError
from tests.base.integration.with_infra.unreachable_postgres import unreachable_session_factory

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


@pytest.fixture
def store(it_session: AsyncSession, it_sessionmaker: async_sessionmaker[AsyncSession]) -> SqlaRateLimitStore:
    # it_session is requested only for its clean-up: it empties every table before the test.
    return SqlaRateLimitStore(session_factory=it_sessionmaker)


async def test_a_hit_is_committed_at_once_on_the_stores_own_connection(
    store: SqlaRateLimitStore, it_session: AsyncSession
) -> None:
    # Decision 27. The login only commits when a login succeeds, so a failed attempt counted inside
    # the request's own transaction would be rolled back, giving an attacker unlimited guesses. A
    # different session, standing in for the rest of the request, must already see the count.
    await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW)

    hits = await it_session.scalar(text("SELECT hits FROM rate_limit_buckets WHERE bucket_key = 'key-a'"))

    assert hits == 1


async def test_each_row_says_when_it_can_be_deleted(store: SqlaRateLimitStore, it_session: AsyncSession) -> None:
    # A row is read as "this window" for one window and as "the previous window" for one more, so
    # it can go two windows after its window starts. The keys are hashed, so the clean-up job
    # (SEC.D5.SY.J1.A1) can't tell which rule a row belongs to; this column tells it instead.
    await store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW)

    expires_at = await it_session.scalar(text("SELECT expires_at FROM rate_limit_buckets WHERE bucket_key = 'key-a'"))

    assert expires_at == datetime(2026, 1, 1, 9, 2, tzinfo=UTC)


async def test_the_table_is_unlogged(store: SqlaRateLimitStore, it_session: AsyncSession) -> None:
    # UNLOGGED skips Postgres's write-ahead log: every counted request writes here, and a count
    # lost in a database crash costs nothing but a reset limit. relpersistence 'u' means unlogged.
    persistence = await it_session.scalar(
        text("SELECT relpersistence FROM pg_class WHERE relname = 'rate_limit_buckets'")
    )

    assert persistence == "u"


@pytest.fixture
async def unreachable_store() -> AsyncIterator[SqlaRateLimitStore]:
    # The database is down: the store's first query is refused.
    async with unreachable_session_factory() as session_factory:
        yield SqlaRateLimitStore(session_factory=session_factory)


@pytest.mark.parametrize(
    "call",
    [
        pytest.param(
            lambda store: store.add_hit(key="key-a", window_start=_NINE_O_CLOCK, window=_WINDOW), id="add_hit"
        ),
        pytest.param(lambda store: store.remove_hit(key="key-a", window_start=_NINE_O_CLOCK), id="remove_hit"),
        pytest.param(lambda store: store.clear(key="key-a"), id="clear"),
    ],
)
async def test_a_database_failure_comes_out_as_a_storage_error(
    unreachable_store: SqlaRateLimitStore, call: Callable[[SqlaRateLimitStore], Awaitable[object]]
) -> None:
    # Plan Decision 7: when the store is down, login answers 503 (it fails closed) rather than
    # letting every guess through. StorageError is what the HTTP routes already turn into 503, as
    # every other Postgres adapter here raises it, so the store must raise it too, and never the
    # driver's own error (which would be a 500 with nothing to say the database is the cause).
    with pytest.raises(StorageError):
        await call(unreachable_store)
