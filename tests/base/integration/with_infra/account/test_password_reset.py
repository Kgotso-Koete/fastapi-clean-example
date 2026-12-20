import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import httpx2
import pytest
from dishka import Provider, Scope
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.events.password_reset_requested import PasswordResetRequestedEvent
from app.base.core.common.ports.email_sender import EmailSender
from app.base.core.common.ports.one_time_token_hasher import OneTimeTokenHasher
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.one_time_token import OneTimeToken
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.main.config.loader import load_password_reset_settings
from app.base.main.worker.tasks import _dispatch
from app.base.outbound.adapters.event_serialization import dotted_path
from app.base.outbound.adapters.outbox_message import OutboxMessage
from app.base.outbound.adapters.sqla_password_reset_token_store import SqlaPasswordResetTokenStore
from app.base.outbound.persistence_sqla.mappings.outbox_message import event_outbox_table
from app.base.outbound.persistence_sqla.mappings.password_reset_token import password_reset_tokens_table
from app.modules.notifications.core.common.events.handlers.send_password_reset_email import SendPasswordResetEmail
from tests.base.integration.with_infra.account.constants import (
    LOG_IN_ENDPOINT,
    PASSWORD_RESET_CONFIRM_ENDPOINT,
    PASSWORD_RESET_ENDPOINT,
    PROFILE_ENDPOINT,
)
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.factories import create_raw_email, create_raw_password, create_user_with_password
from tests.base.integration.with_infra.spy_email_sender import SpyEmailSender

# Resetting a forgotten password by email (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D4.US.J1.A1")


@pytest.fixture
def it_spy_email_sender() -> SpyEmailSender:
    return SpyEmailSender()


@pytest.fixture
def it_di_overrides(it_spy_email_sender: SpyEmailSender) -> Sequence[Provider]:
    # Emails go to the spy, so the journey test can read the link the user would click.
    provider = Provider()
    provider.provide(lambda: it_spy_email_sender, provides=EmailSender, scope=Scope.APP)
    return (provider,)


# The two password-reset routes (docs/plans/17-security.md, Step 4b) through the real app, database
# and CSRF check. Asking answers 204 whether or not the email has an account; confirming with a
# stored token sets the new password and logs every session out. The email itself is the email
# handler's job, tested with it.

_INVALID_LINK = "This link is invalid or has expired."


async def _count_tokens(it_session: AsyncSession, user_id: UserId) -> int:
    stmt = (
        select(func.count())
        .select_from(password_reset_tokens_table)
        .where(
            password_reset_tokens_table.c.user_id == user_id,
        )
    )
    return (await it_session.scalar(stmt)) or 0


async def _store_token(it_session: AsyncSession, it_fastapi_app: FastAPI, user_id: UserId) -> OneTimeToken:
    """
    A reset token stored for the user, as RequestPasswordReset stores one, returned so the test can
    send it back. The app's own hasher (the pepper's sub-key) hashes it, so the route finds it.
    """
    token = OneTimeToken.generate()
    hasher = await it_fastapi_app.state.dishka_container.get(OneTimeTokenHasher)
    store = SqlaPasswordResetTokenStore(it_session)
    await store.replace(
        user_id=user_id,
        token_hash=hasher.hash(token),
        expires_at=UtcDatetime(datetime.now(UTC) + timedelta(minutes=30)),
    )
    await it_session.commit()
    return token


async def test_asking_for_an_accounts_email_answers_204_and_stores_a_token(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    email = create_raw_email()
    user = await create_user_with_password(it_user_service, raw_email=email)
    it_session.add(user)
    await it_session.commit()

    r = await it_client.post(PASSWORD_RESET_ENDPOINT, json={"email": email})

    assert r.status_code == 204
    assert await _count_tokens(it_session, user.id_) == 1


async def test_asking_for_an_email_with_no_account_answers_the_same_204(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
) -> None:
    r = await it_client.post(PASSWORD_RESET_ENDPOINT, json={"email": create_raw_email()})

    # The same answer as for a real account, so the route can't be used to list accounts.
    assert r.status_code == 204
    assert (await it_session.scalar(select(func.count()).select_from(password_reset_tokens_table))) == 0


async def test_asking_with_text_that_isnt_an_email_answers_400(it_client: httpx2.AsyncClient) -> None:
    r = await it_client.post(PASSWORD_RESET_ENDPOINT, json={"email": "not-an-email"})

    assert r.status_code == 400


async def test_a_stored_token_sets_the_new_password(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_fastapi_app: FastAPI,
) -> None:
    old_password = create_raw_password()
    new_password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=old_password)
    it_session.add(user)
    await it_session.commit()
    token = await _store_token(it_session, it_fastapi_app, user.id_)

    r = await it_client.post(
        PASSWORD_RESET_CONFIRM_ENDPOINT,
        json={"token": token.value, "new_password": new_password},
    )

    assert r.status_code == 204
    # The new password logs in; the old one no longer does.
    identifier = user.username.value
    old_login = await it_client.post(LOG_IN_ENDPOINT, json={"identifier": identifier, "password": old_password})
    assert old_login.status_code == 401
    await authenticate(it_client, identifier, new_password)


async def test_a_reset_logs_out_every_existing_session(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_fastapi_app: FastAPI,
) -> None:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    # Someone is logged in as this user (perhaps the attacker the owner is locking out).
    await authenticate(it_client, user.username.value, password)
    assert (await it_client.get(PROFILE_ENDPOINT)).status_code == 200
    token = await _store_token(it_session, it_fastapi_app, user.id_)

    r = await it_client.post(
        PASSWORD_RESET_CONFIRM_ENDPOINT,
        json={"token": token.value, "new_password": create_raw_password()},
    )

    assert r.status_code == 204
    assert (await it_client.get(PROFILE_ENDPOINT)).status_code == 401


async def test_a_token_works_only_once(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_fastapi_app: FastAPI,
) -> None:
    user = await create_user_with_password(it_user_service)
    it_session.add(user)
    await it_session.commit()
    token = await _store_token(it_session, it_fastapi_app, user.id_)
    first = await it_client.post(
        PASSWORD_RESET_CONFIRM_ENDPOINT,
        json={"token": token.value, "new_password": create_raw_password()},
    )
    assert first.status_code == 204

    second = await it_client.post(
        PASSWORD_RESET_CONFIRM_ENDPOINT,
        json={"token": token.value, "new_password": create_raw_password()},
    )

    assert second.status_code == 400
    assert _INVALID_LINK in second.text


async def test_a_malformed_token_answers_400_with_the_same_message(it_client: httpx2.AsyncClient) -> None:
    r = await it_client.post(
        PASSWORD_RESET_CONFIRM_ENDPOINT,
        json={"token": "too-short", "new_password": create_raw_password()},
    )

    assert r.status_code == 400
    assert _INVALID_LINK in r.text


async def test_a_weak_new_password_answers_400_and_keeps_the_token(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_fastapi_app: FastAPI,
) -> None:
    user = await create_user_with_password(it_user_service)
    it_session.add(user)
    await it_session.commit()
    token = await _store_token(it_session, it_fastapi_app, user.id_)

    r = await it_client.post(PASSWORD_RESET_CONFIRM_ENDPOINT, json={"token": token.value, "new_password": "short"})

    # Refused for the password, and the link still works for a second try.
    assert r.status_code == 400
    assert await _count_tokens(it_session, user.id_) == 1


async def test_the_whole_journey_from_asking_to_logging_in_with_the_new_password(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_spy_email_sender: SpyEmailSender,
) -> None:
    # The journey test for this story (AGENTS.md 6.1): every step a user takes, through the real
    # stack, with the worker's own delivery code in the middle.
    email = create_raw_email()
    new_password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_email=email)
    it_session.add(user)
    await it_session.commit()

    # 1. The user asks for a reset. With Celery on, the email waits in the outbox, link and all
    # (Decision 70), and nothing is sent by the time the answer comes back.
    r = await it_client.post(PASSWORD_RESET_ENDPOINT, json={"email": email})
    assert r.status_code == 204
    outbox_message = await it_session.scalar(
        select(OutboxMessage).where(
            event_outbox_table.c.event_type == dotted_path(PasswordResetRequestedEvent),
            event_outbox_table.c.handler_type == dotted_path(SendPasswordResetEmail),
        ),
    )
    assert isinstance(outbox_message, OutboxMessage)
    assert it_spy_email_sender.sent == []

    # 2. The worker delivers it: the same code its Celery task runs for each relayed outbox row.
    await _dispatch(outbox_message.event_type, outbox_message.handler_type, outbox_message.payload)
    [sent] = it_spy_email_sender.sent
    assert sent["to_emails"] == [email]

    # 3. The link in the email is the configured page with the token after "#token=".
    link_prefix = re.escape(f"{load_password_reset_settings().LINK_URL}#token=")
    match = re.search(rf'href="{link_prefix}([A-Za-z0-9_-]{{43}})"', sent["html_body"])
    assert match is not None

    # 4. The user opens it and chooses a new password, which then logs in.
    r = await it_client.post(
        PASSWORD_RESET_CONFIRM_ENDPOINT,
        json={"token": match.group(1), "new_password": new_password},
    )
    assert r.status_code == 204
    await authenticate(it_client, email, new_password)
