from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import Select, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.user import User
from app.base.core.common.services.user import UserService
from app.base.outbound.adapters.sqla_account_eraser import SqlaAccountEraser
from app.base.outbound.persistence_sqla.mappings.auth_session import auth_sessions_table
from app.base.outbound.persistence_sqla.mappings.outbox_message import event_outbox_table
from app.base.outbound.persistence_sqla.mappings.user import users_table
from tests.base.integration.with_infra.factories import create_user

# Deleting my account (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A3")

# SqlaAccountEraser (docs/plans/17-security.md, Step 5d) against the real Postgres tables: the
# user's row goes, its cascades take what hangs off it, and every outbox row that names the user,
# by id or email address, goes too, so no email about them is sent after they asked to be deleted.

NOW = datetime.now(UTC)


async def _persist_user(it_session: AsyncSession, it_user_service: UserService, email: str | None = None) -> User:
    user = create_user(it_user_service, raw_email=email)
    it_session.add(user)
    await it_session.commit()
    return user


async def _add_session(it_session: AsyncSession, user: User) -> str:
    # A login session row, as AuthService stores one; its id is the cookie's value.
    session_id = uuid4().hex
    await it_session.execute(
        insert(auth_sessions_table).values(
            id=session_id, user_id=user.id_, expiration=NOW + timedelta(minutes=5), created_at=NOW
        )
    )
    await it_session.commit()
    return session_id


async def _add_outbox_row(it_session: AsyncSession, payload: dict[str, object]) -> None:
    # An event waiting for the worker, as SqlaOutboxRepository stores one.
    await it_session.execute(
        insert(event_outbox_table).values(
            id=uuid4(),
            event_type="app.example.SomethingHappenedEvent",
            handler_type="app.example.SendSomethingEmail",
            payload=payload,
            created_at=NOW,
        )
    )
    await it_session.commit()


async def _count(it_session: AsyncSession, statement: Select[tuple[int]]) -> int:
    it_session.expire_all()
    return int(await it_session.scalar(statement) or 0)


async def test_erasing_deletes_the_user_and_what_hangs_off_it(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user = await _persist_user(it_session, it_user_service)
    other = await _persist_user(it_session, it_user_service)
    await _add_session(it_session, user)
    await _add_session(it_session, other)
    sut = SqlaAccountEraser(it_session)

    await sut.erase(user)
    await it_session.commit()

    users_left = select(func.count()).select_from(users_table).where(users_table.c.id == user.id_)
    sessions_left = (
        select(func.count()).select_from(auth_sessions_table).where(auth_sessions_table.c.user_id == user.id_)
    )
    others_sessions = (
        select(func.count()).select_from(auth_sessions_table).where(auth_sessions_table.c.user_id == other.id_)
    )
    assert await _count(it_session, users_left) == 0
    # The session went with the account (ON DELETE CASCADE), so it can't be used again.
    assert await _count(it_session, sessions_left) == 0
    assert await _count(it_session, others_sessions) == 1


async def test_erasing_deletes_the_outbox_rows_that_name_the_user_and_keeps_the_rest(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user = await _persist_user(it_session, it_user_service, email="peter.parker@dailybugle.com")
    # Another account whose address contains peter's as a substring: a careless match would take
    # its email too.
    other = await _persist_user(it_session, it_user_service, email="mj.peter.parker@dailybugle.com")
    # Copied out now: after expire_all() below, reading an attribute would make SQLAlchemy reload
    # it synchronously, which async sessions forbid.
    other_id = str(other.id_)
    await _add_outbox_row(it_session, {"user_id": str(user.id_), "username": "peter-parker"})
    await _add_outbox_row(it_session, {"invitee_email": "peter.parker@dailybugle.com", "role": "member"})
    await _add_outbox_row(it_session, {"user_id": other_id, "email": "mj.peter.parker@dailybugle.com"})
    sut = SqlaAccountEraser(it_session)

    await sut.erase(user)
    await it_session.commit()

    it_session.expire_all()
    payloads = list((await it_session.scalars(select(event_outbox_table.c.payload))).all())
    # Peter's two rows, by id and by address, are gone; the other account's row stays.
    assert payloads == [{"user_id": other_id, "email": "mj.peter.parker@dailybugle.com"}]
