from sqlalchemy import delete
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.expired_data_purger import ExpiredDataPurger, PurgeCounts
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.exceptions import StorageError
from app.base.outbound.persistence_sqla.mappings.auth_session import auth_sessions_table
from app.base.outbound.persistence_sqla.mappings.rate_limit_bucket import rate_limit_buckets_table


class SqlaExpiredDataPurger(ExpiredDataPurger):
    """
    Deletes ended sessions and finished rate-limit counts in Postgres (docs/plans/17-security.md,
    Step 5f; SEC.D5.SY.J1.A1). One DELETE each, by the row's own expiry. A session past its
    absolute lifetime is caught too: a refresh never moves `expiration` past that deadline
    (Decision 53). The Redis store needs nothing here: its counts expire themselves.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def purge(self, *, now: UtcDatetime) -> PurgeCounts:
        sessions = (
            delete(auth_sessions_table)
            .where(auth_sessions_table.c.expiration <= now.value)
            .returning(auth_sessions_table.c.id)
        )
        counts = (
            delete(rate_limit_buckets_table)
            .where(rate_limit_buckets_table.c.expires_at <= now.value)
            .returning(rate_limit_buckets_table.c.bucket_key)
        )
        try:
            # RETURNING hands back the deleted rows' keys, so the report counts what really went.
            deleted_sessions = (await self._session.execute(sessions)).all()
            deleted_counts = (await self._session.execute(counts)).all()
        except SQLAlchemyError as e:
            raise StorageError from e
        return PurgeCounts(sessions=len(deleted_sessions), rate_limit_counts=len(deleted_counts))
