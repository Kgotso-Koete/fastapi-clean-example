from sqlalchemy import Text, cast, delete, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.account_eraser import AccountEraser
from app.base.core.common.entities.user import User
from app.base.outbound.exceptions import StorageError
from app.base.outbound.persistence_sqla.mappings.outbox_message import event_outbox_table


class SqlaAccountEraser(AccountEraser):
    """
    Erases an account in Postgres (docs/plans/17-security.md, Step 5d; SEC.D5.US.J1.A3).

    Works inside the request's own transaction (the caller commits), so the account, what the
    modules' participants deleted and the outbox clean-up go together, or not at all.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def erase(self, user: User) -> None:
        payload_text = cast(event_outbox_table.c.payload, Text)
        # A payload is JSON, so a value the user owns appears in it in double quotes. Matching the
        # quoted value means "mj.peter.parker@..." is never taken for "peter.parker@...".
        # autoescape keeps a "_" or "%" in an email address from acting as a LIKE wildcard.
        names_the_user = or_(
            payload_text.contains(f'"{user.id_}"', autoescape=True),
            payload_text.contains(f'"{user.email.value}"', autoescape=True),
        )
        try:
            await self._session.execute(delete(event_outbox_table).where(names_the_user))
            # The row itself, through the session that loaded it. The database's ON DELETE rules
            # do the rest: CASCADE removes sessions, API keys, memberships, invitations and the
            # reset token; SET NULL clears the user's name off organizations they created and
            # invitations they sent (Step 5a).
            await self._session.delete(user)
            await self._session.flush()
        except SQLAlchemyError as e:
            raise StorageError from e
