from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.expired_data_purger import PurgeCounts
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.adapters.sqla_expired_data_purger import SqlaExpiredDataPurger
from app.base.outbound.persistence_sqla.mappings.auth_session import auth_sessions_table
from app.base.outbound.persistence_sqla.mappings.rate_limit_bucket import rate_limit_buckets_table
from tests.base.integration.with_infra.factories import create_user

# Keeping personal information no longer than needed (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.SY.J1.A1")

# SqlaExpiredDataPurger (docs/plans/17-security.md, Step 5f) against the real Postgres tables: ended
# sessions and finished rate-limit counts go, by their own expiry times; live ones stay.

NOW = datetime.now(UTC)


async def _add_session(it_session: AsyncSession, user_id: object, *, expires_in: timedelta) -> str:
    session_id = uuid4().hex
    await it_session.execute(
        insert(auth_sessions_table).values(
            id=session_id, user_id=user_id, expiration=NOW + expires_in, created_at=NOW - timedelta(hours=1)
        )
    )
    return session_id


async def _add_count(it_session: AsyncSession, *, expires_in: timedelta) -> str:
    # A hashed key, as RateLimiter stores one (Decision 26).
    key = uuid4().hex * 2
    await it_session.execute(
        insert(rate_limit_buckets_table).values(
            bucket_key=key, window_start=NOW - timedelta(minutes=5), hits=1, expires_at=NOW + expires_in
        )
    )
    return key


async def test_deletes_ended_sessions_and_finished_counts_and_keeps_live_ones(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user = create_user(it_user_service)
    it_session.add(user)
    await it_session.commit()
    user_id = user.id_
    await _add_session(it_session, user_id, expires_in=-timedelta(minutes=10))
    await _add_session(it_session, user_id, expires_in=-timedelta(seconds=1))
    live_session = await _add_session(it_session, user_id, expires_in=timedelta(minutes=4))
    await _add_count(it_session, expires_in=-timedelta(minutes=1))
    live_count = await _add_count(it_session, expires_in=timedelta(minutes=1))
    await it_session.commit()
    sut = SqlaExpiredDataPurger(it_session)

    counts = await sut.purge(now=UtcDatetime(NOW))
    await it_session.commit()

    assert counts == PurgeCounts(sessions=2, rate_limit_counts=1)
    it_session.expire_all()
    assert list((await it_session.scalars(select(auth_sessions_table.c.id))).all()) == [live_session]
    assert list((await it_session.scalars(select(rate_limit_buckets_table.c.bucket_key))).all()) == [live_count]
