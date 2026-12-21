"""
A Postgres that's down, for tests of what the app does when its database can't be reached
(docs/plans/17-security.md, Decision 7: login fails closed with 503, the request limit fails open).

The address is port 1 on the test container itself, where nothing listens, so every connection is
refused at once: exactly what the driver sees when the database container is stopped (the same
"connection refused" as `curl http://127.0.0.1:1`). No test has to stop the real database, which
every other test is using.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dishka import Provider, Scope, provide
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.base.core.common.ports.rate_limit_store import RateLimitStore
from app.base.outbound.adapters.sqla_rate_limit_store import SqlaRateLimitStore

UNREACHABLE_POSTGRES_DSN = "postgresql+psycopg://user:password@127.0.0.1:1/db"


@asynccontextmanager
async def unreachable_session_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """A session factory whose every query fails to connect. Building the engine never connects."""
    engine = create_async_engine(UNREACHABLE_POSTGRES_DSN, connect_args={"connect_timeout": 1})
    try:
        yield async_sessionmaker(bind=engine, class_=AsyncSession)
    finally:
        await engine.dispose()


class RateLimitStoreIsDown(Provider):
    """
    Replaces the store holding the abuse limits' counts with one whose database is down, for the
    login, sign-up and request-limit tests of what each limit does without its counts.
    """

    scope = Scope.APP

    @provide
    async def provide_rate_limit_store(self) -> AsyncIterator[RateLimitStore]:
        async with unreachable_session_factory() as session_factory:
            yield SqlaRateLimitStore(session_factory=session_factory)
