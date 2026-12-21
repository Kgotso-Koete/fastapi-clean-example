from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserRole
from app.base.core.common.events.password_changed import PasswordChangedEvent
from app.base.core.common.ports.one_time_token_hasher import OneTimeTokenHasher
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.one_time_token import OneTimeToken
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.adapters.event_serialization import dotted_path
from app.base.outbound.adapters.outbox_message import OutboxMessage
from app.base.outbound.adapters.sqla_password_reset_token_store import SqlaPasswordResetTokenStore
from app.base.outbound.persistence_sqla.mappings.outbox_message import event_outbox_table
from app.modules.notifications.core.common.events.handlers.send_password_changed_email import (
    SendPasswordChangedEmail,
)
from tests.base.integration.with_infra.account.constants import (
    CHANGE_PASSWORD_ENDPOINT,
    PASSWORD_RESET_CONFIRM_ENDPOINT,
)
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.factories import create_raw_password, create_user_with_password
from tests.base.integration.with_infra.users.constants import USERS_ENDPOINT

# The "your password was changed" email (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D4.SY.J1.A1")

# Every way a password changes through the web app queues "your password was changed" for the
# account's owner (docs/plans/17-security.md, Step 4h; Decision 71): a reset link, the user's own
# change, and an admin setting it. With Celery on, the email waits in the outbox; the email itself
# is SendPasswordChangedEmail's own tests' job.


async def _queued_emails_to(it_session: AsyncSession, email: str) -> list[OutboxMessage]:
    """The "your password was changed" emails waiting in the outbox for this address."""
    rows = await it_session.scalars(
        select(OutboxMessage).where(
            event_outbox_table.c.event_type == dotted_path(PasswordChangedEvent),
            event_outbox_table.c.handler_type == dotted_path(SendPasswordChangedEmail),
        ),
    )
    return [row for row in rows if row.payload["email"] == email]


async def test_changing_my_own_password_queues_the_email_to_me(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    await authenticate(it_client, user.username.value, password)

    r = await it_client.put(
        CHANGE_PASSWORD_ENDPOINT,
        json={"current_password": password, "new_password": create_raw_password()},
    )

    assert r.status_code == 204
    assert len(await _queued_emails_to(it_session, user.email.value)) == 1


async def test_a_refused_change_queues_no_email(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    await authenticate(it_client, user.username.value, password)

    # The wrong current password: the original ChangePassword refuses (403), and nothing changed.
    r = await it_client.put(
        CHANGE_PASSWORD_ENDPOINT,
        json={"current_password": create_raw_password(), "new_password": create_raw_password()},
    )

    assert r.status_code == 403
    assert await _queued_emails_to(it_session, user.email.value) == []


async def test_an_admin_setting_my_password_queues_the_email_to_me_not_the_admin(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    admin_password = create_raw_password()
    admin = await create_user_with_password(it_user_service, raw_password=admin_password, role=UserRole.ADMIN)
    target = await create_user_with_password(it_user_service)
    it_session.add_all([admin, target])
    await it_session.commit()
    await authenticate(it_client, admin.username.value, admin_password)

    r = await it_client.put(f"{USERS_ENDPOINT}{target.id_}/password/", json={"password": create_raw_password()})

    assert r.status_code == 204
    assert len(await _queued_emails_to(it_session, target.email.value)) == 1
    assert await _queued_emails_to(it_session, admin.email.value) == []


async def test_a_reset_link_queues_the_email_to_me(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_fastapi_app: FastAPI,
) -> None:
    user = await create_user_with_password(it_user_service)
    it_session.add(user)
    await it_session.commit()
    # A reset token stored for the user, as RequestPasswordReset stores one.
    token = OneTimeToken.generate()
    hasher = await it_fastapi_app.state.dishka_container.get(OneTimeTokenHasher)
    await SqlaPasswordResetTokenStore(it_session).replace(
        user_id=user.id_,
        token_hash=hasher.hash(token),
        expires_at=UtcDatetime(datetime.now(UTC) + timedelta(minutes=30)),
    )
    await it_session.commit()

    r = await it_client.post(
        PASSWORD_RESET_CONFIRM_ENDPOINT,
        json={"token": token.value, "new_password": create_raw_password()},
    )

    assert r.status_code == 204
    assert len(await _queued_emails_to(it_session, user.email.value)) == 1
