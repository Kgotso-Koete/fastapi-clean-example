from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.base.core.common.ports.rate_limit_store import RateLimitStore, WindowCounts
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.adapters.rate_limit_bucket import RateLimitBucket
from app.base.outbound.exceptions import StorageError
from app.base.outbound.persistence_sqla.mappings.rate_limit_bucket import rate_limit_buckets_table


class SqlaRateLimitStore(RateLimitStore):
    """
    Keeps the abuse-limit counts in Postgres, the default store (docs/plans/17-security.md, D1;
    Decisions 24, 27 and 28).

    It only stores. RateLimiter (core/common/services/rate_limiter.py) works out the windows and
    decides who is over a limit; this class adds hits and reads counts back.

    Each call opens its own short session from the app's session factory and commits at once
    (Decision 27), like borrowing a connection from the pool for one statement and handing it
    straight back. It never joins the request's own transaction: the login only commits when a
    login succeeds, so a failed attempt counted inside that transaction would be rolled back,
    giving an attacker unlimited guesses.

    Any database failure (Postgres down, a dropped connection, a timeout) comes out as
    StorageError, as from every other Postgres adapter here. The login route turns that into 503,
    so login fails closed (plan Decision 7): with no counts it can't tell a guesser from the
    owner, so it turns everyone away for now rather than allowing unlimited guessing.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def add_hit(self, *, key: str, window_start: UtcDatetime, window: timedelta) -> WindowCounts:
        # One statement adds the hit: a new row with hits = 1, or, when the row is already there,
        # hits + 1. Postgres guarantees ON CONFLICT DO UPDATE is atomic even when many requests
        # arrive at once: each one waits for the row, adds its 1, and gets back its own count, so
        # no two requests read the same number and both slip under a limit.
        #
        # Built from the table's columns, as the other adapters build their filters (for example
        # SqlaOutboxRepository's event_outbox_table.c.processed_at): RateLimitBucket is a plain
        # dataclass, so mypy can't see its attributes as SQL expressions.
        buckets = rate_limit_buckets_table.c
        add_one = (
            insert(rate_limit_buckets_table)
            .values(
                bucket_key=key,
                window_start=window_start.value,
                hits=1,
                # Read as "this window" for one window and "the previous one" for one more.
                expires_at=window_start.value + 2 * window,
            )
            .on_conflict_do_update(
                index_elements=[buckets.bucket_key, buckets.window_start],
                set_={"hits": buckets.hits + 1},
            )
            .returning(buckets.hits)
        )
        # The previous window's count, or 0 when that window had no hits.
        read_previous = select(buckets.hits).where(
            buckets.bucket_key == key,
            buckets.window_start == window_start.value - window,
        )

        # begin() commits when the block ends, so the count is saved before this method returns.
        try:
            async with self._session_factory() as session, session.begin():
                current = (await session.execute(add_one)).scalar_one()
                previous = (await session.execute(read_previous)).scalar_one_or_none() or 0
        except SQLAlchemyError as e:
            raise StorageError from e

        return WindowCounts(current=current, previous=previous)

    async def remove_hit(self, *, key: str, window_start: UtcDatetime) -> None:
        # One hit back off that window's row (Decision 30). "hits > 0" keeps it from going below
        # zero, and when the window has no row at all the UPDATE simply matches nothing, so a
        # refund can never hand out extra attempts. Like add_hit, it commits at once, on its own.
        buckets = rate_limit_buckets_table.c
        take_one_back = (
            update(rate_limit_buckets_table)
            .where(
                buckets.bucket_key == key,
                buckets.window_start == window_start.value,
                buckets.hits > 0,
            )
            .values(hits=buckets.hits - 1)
        )
        try:
            async with self._session_factory() as session, session.begin():
                await session.execute(take_one_back)
        except SQLAlchemyError as e:
            raise StorageError from e

    async def clear(self, *, key: str) -> None:
        # Every window of this key, so it starts again from zero; other keys are left alone.
        try:
            async with self._session_factory() as session, session.begin():
                await session.execute(delete(RateLimitBucket).where(rate_limit_buckets_table.c.bucket_key == key))
        except SQLAlchemyError as e:
            raise StorageError from e
