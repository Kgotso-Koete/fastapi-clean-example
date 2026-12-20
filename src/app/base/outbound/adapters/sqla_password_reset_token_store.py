from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.password_reset_token_store import PasswordResetTokenStore
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.ports.one_time_token_hasher import OneTimeTokenHash
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.exceptions import StorageError
from app.base.outbound.persistence_sqla.mappings.password_reset_token import password_reset_tokens_table


class SqlaPasswordResetTokenStore(PasswordResetTokenStore):
    """
    The password-reset tokens in Postgres (docs/plans/17-security.md, Step 4b; SEC.D4.US.J1.A1).

    It works inside the request's own transaction (the caller commits), so a token stored for a
    reset request commits together with its event's outbox row, and a token used up by a reset
    that then fails comes back when the transaction rolls back. Each method is one SQL statement,
    so two requests at the same moment can't both win.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def replace(self, *, user_id: UserId, token_hash: OneTimeTokenHash, expires_at: UtcDatetime) -> None:
        tokens = password_reset_tokens_table.c
        # INSERT ... ON CONFLICT (user_id) DO UPDATE: the account's first token is inserted, and a
        # later one overwrites it, so the older email's link stops working.
        statement = (
            insert(password_reset_tokens_table)
            .values(user_id=user_id, token_hash=token_hash, expires_at=expires_at.value)
            .on_conflict_do_update(
                index_elements=[tokens.user_id],
                set_={"token_hash": token_hash, "expires_at": expires_at.value},
            )
        )
        try:
            await self._session.execute(statement)
        except SQLAlchemyError as e:
            raise StorageError from e

    async def consume(self, *, token_hash: OneTimeTokenHash, now: UtcDatetime) -> UserId | None:
        tokens = password_reset_tokens_table.c
        # DELETE ... RETURNING: the token is removed and read in one step, so the same link used
        # twice at once finds a row only the first time. An expired token is deleted too, since it
        # can never work again, and gives nothing.
        statement = (
            delete(password_reset_tokens_table)
            .where(tokens.token_hash == token_hash)
            .returning(tokens.user_id, tokens.expires_at)
        )
        try:
            result = await self._session.execute(statement)
        except SQLAlchemyError as e:
            raise StorageError from e
        row = result.one_or_none()
        if row is None:
            return None
        # Expired at expires_at exactly, as the port says.
        return UserId(row.user_id) if now.value < row.expires_at else None
