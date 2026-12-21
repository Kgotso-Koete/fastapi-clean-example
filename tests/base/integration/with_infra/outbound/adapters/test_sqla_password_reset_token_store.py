from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.ports.one_time_token_hasher import OneTimeTokenHash
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.adapters.sqla_password_reset_token_store import SqlaPasswordResetTokenStore
from app.base.outbound.persistence_sqla.mappings.user import users_table
from tests.base.integration.with_infra.factories import create_user

# Resetting a forgotten password by email (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D4.US.J1.A1")

# SqlaPasswordResetTokenStore (docs/plans/17-security.md, Step 4b) against the real Postgres table:
# one live token per account, used up by its first successful use, and gone when its account is.
# The store is built directly on it_session, as the API-key repository's tests build theirs.

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
IN_30_MINUTES = UtcDatetime(NOW + timedelta(minutes=30))
# Keyed SHA-256 hex digests are 64 characters; these stand in for two of them.
FIRST_HASH = OneTimeTokenHash("a" * 64)
SECOND_HASH = OneTimeTokenHash("b" * 64)


async def _persist_user(it_session: AsyncSession, it_user_service: UserService) -> UserId:
    # A real users row, for the token's foreign key.
    user = create_user(it_user_service)
    it_session.add(user)
    await it_session.commit()
    return user.id_


async def test_a_stored_token_gives_its_account_once(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user_id = await _persist_user(it_session, it_user_service)
    sut = SqlaPasswordResetTokenStore(it_session)
    await sut.replace(user_id=user_id, token_hash=FIRST_HASH, expires_at=IN_30_MINUTES)
    await it_session.commit()

    first_use = await sut.consume(token_hash=FIRST_HASH, now=UtcDatetime(NOW))
    await it_session.commit()
    second_use = await sut.consume(token_hash=FIRST_HASH, now=UtcDatetime(NOW))

    assert first_use == user_id
    assert second_use is None


async def test_a_new_token_replaces_the_accounts_older_one(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user_id = await _persist_user(it_session, it_user_service)
    sut = SqlaPasswordResetTokenStore(it_session)
    await sut.replace(user_id=user_id, token_hash=FIRST_HASH, expires_at=IN_30_MINUTES)
    await it_session.commit()
    await sut.replace(user_id=user_id, token_hash=SECOND_HASH, expires_at=IN_30_MINUTES)
    await it_session.commit()

    # The older email's link no longer works; the newer one does.
    assert await sut.consume(token_hash=FIRST_HASH, now=UtcDatetime(NOW)) is None
    assert await sut.consume(token_hash=SECOND_HASH, now=UtcDatetime(NOW)) == user_id


async def test_an_expired_token_gives_nothing(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user_id = await _persist_user(it_session, it_user_service)
    sut = SqlaPasswordResetTokenStore(it_session)
    await sut.replace(user_id=user_id, token_hash=FIRST_HASH, expires_at=IN_30_MINUTES)
    await it_session.commit()

    # At the moment it expires, and after.
    assert await sut.consume(token_hash=FIRST_HASH, now=IN_30_MINUTES) is None
    assert await sut.consume(token_hash=FIRST_HASH, now=UtcDatetime(NOW + timedelta(hours=1))) is None


async def test_an_unknown_token_gives_nothing(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user_id = await _persist_user(it_session, it_user_service)
    sut = SqlaPasswordResetTokenStore(it_session)
    await sut.replace(user_id=user_id, token_hash=FIRST_HASH, expires_at=IN_30_MINUTES)
    await it_session.commit()

    assert await sut.consume(token_hash=SECOND_HASH, now=UtcDatetime(NOW)) is None


async def test_each_account_keeps_its_own_token(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    first_user = await _persist_user(it_session, it_user_service)
    second_user = await _persist_user(it_session, it_user_service)
    sut = SqlaPasswordResetTokenStore(it_session)
    await sut.replace(user_id=first_user, token_hash=FIRST_HASH, expires_at=IN_30_MINUTES)
    await sut.replace(user_id=second_user, token_hash=SECOND_HASH, expires_at=IN_30_MINUTES)
    await it_session.commit()

    # One account asking again never cancels another account's link.
    assert await sut.consume(token_hash=FIRST_HASH, now=UtcDatetime(NOW)) == first_user
    assert await sut.consume(token_hash=SECOND_HASH, now=UtcDatetime(NOW)) == second_user


async def test_a_deleted_accounts_token_goes_with_it(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user_id = await _persist_user(it_session, it_user_service)
    sut = SqlaPasswordResetTokenStore(it_session)
    await sut.replace(user_id=user_id, token_hash=FIRST_HASH, expires_at=IN_30_MINUTES)
    await it_session.commit()

    # Deleting the users row (as account deletion will, SEC.D5.US.J1.A3) deletes its token too, by
    # the foreign key's ON DELETE CASCADE.
    await it_session.execute(delete(users_table).where(users_table.c.id == user_id))
    await it_session.commit()

    assert await sut.consume(token_hash=FIRST_HASH, now=UtcDatetime(NOW)) is None
