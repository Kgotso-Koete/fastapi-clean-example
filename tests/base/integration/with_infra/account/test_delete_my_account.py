from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import uuid4

import httpx2
import pytest
from dishka import Provider, Scope
from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.events.account_deleted import AccountDeletedEvent
from app.base.core.common.events.handlers.delete_account_files import DeleteAccountFiles
from app.base.core.common.events.handlers.sync_account_search_index import SyncAccountSearchIndex
from app.base.core.common.ports.email_sender import EmailSender
from app.base.core.common.services.user import UserService
from app.base.main.worker.tasks import _dispatch
from app.base.outbound.adapters.event_serialization import dotted_path
from app.base.outbound.adapters.outbox_message import OutboxMessage
from app.base.outbound.persistence_sqla.mappings.outbox_message import event_outbox_table
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.modules.notifications.core.common.events.handlers.send_account_deleted_email import (
    SendAccountDeletedEmail,
)
from tests.base.integration.with_infra.account.constants import (
    AUTH_COOKIE_NAME,
    DELETE_ACCOUNT_ENDPOINT,
    LOG_IN_ENDPOINT,
    PROFILE_ENDPOINT,
)
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.factories import create_raw_password, create_user_with_password
from tests.base.integration.with_infra.spy_email_sender import SpyEmailSender

# Deleting my account (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A3")

# POST /api/v1/account/delete/ (docs/plans/17-security.md, Step 5d; Decisions 79 and 80) through the
# real app, database and CSRF check, for an account that runs no organization; the last-Owner
# refusal is Organizations' own test (test_account_deletion.py there). The use case's order is its
# unit tests', the eraser's SQL its integration tests'.


@pytest.fixture
def it_spy_email_sender() -> SpyEmailSender:
    return SpyEmailSender()


@pytest.fixture
def it_di_overrides(it_spy_email_sender: SpyEmailSender) -> Sequence[Provider]:
    # Emails go to the spy, so the journey test can read the confirmation.
    provider = Provider()
    provider.provide(lambda: it_spy_email_sender, provides=EmailSender, scope=Scope.APP)
    return (provider,)


class _Account:
    """A logged-in account's plain values, copied out before anything expires them."""

    def __init__(self, user_id: object, username: str, email: str, password: str) -> None:
        self.user_id = user_id
        self.username = username
        self.email = email
        self.password = password


async def _logged_in_account(
    it_client: httpx2.AsyncClient, it_session: AsyncSession, it_user_service: UserService
) -> _Account:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    account = _Account(user.id_, user.username.value, user.email.value, password)
    await authenticate(it_client, account.username, account.password)
    return account


async def _users_with_id(it_session: AsyncSession, user_id: object) -> int:
    it_session.expire_all()
    statement = select(func.count()).select_from(users_table).where(users_table.c.id == user_id)
    return int(await it_session.scalar(statement) or 0)


async def test_my_password_deletes_my_account_ends_my_session_and_i_cant_log_in_again(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    account = await _logged_in_account(it_client, it_session, it_user_service)

    r = await it_client.post(DELETE_ACCOUNT_ENDPOINT, json={"password": account.password})

    assert r.status_code == 204
    # The session cookie is cleared in the same answer, so the browser holds no dead session.
    assert it_client.cookies.get(AUTH_COOKIE_NAME) is None
    assert await _users_with_id(it_session, account.user_id) == 0
    assert (await it_client.get(PROFILE_ENDPOINT)).status_code == 401
    logged_in_again = await it_client.post(
        LOG_IN_ENDPOINT, json={"identifier": account.username, "password": account.password}
    )
    assert logged_in_again.status_code == 401


async def test_a_wrong_password_answers_403_and_keeps_the_account(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    account = await _logged_in_account(it_client, it_session, it_user_service)

    r = await it_client.post(DELETE_ACCOUNT_ENDPOINT, json={"password": "Wrong-Password-1"})

    # 403, as a wrong current password gets when changing it: the session is real, the proof isn't.
    assert r.status_code == 403
    assert await _users_with_id(it_session, account.user_id) == 1
    assert (await it_client.get(PROFILE_ENDPOINT)).status_code == 200


async def test_not_logged_in_answers_401(it_client: httpx2.AsyncClient) -> None:
    r = await it_client.post(DELETE_ACCOUNT_ENDPOINT, json={"password": "SpideySense2024!"})

    assert r.status_code == 401


async def test_waiting_emails_about_me_go_and_the_confirmation_reaches_my_old_address(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_spy_email_sender: SpyEmailSender,
) -> None:
    # The journey test for this story (AGENTS.md 6.1): a pending email about me, my deletion,
    # then the worker's own delivery code sending the confirmation.
    account = await _logged_in_account(it_client, it_session, it_user_service)
    # An email about me still waiting in the outbox, as a welcome email would.
    await it_session.execute(
        insert(event_outbox_table).values(
            id=uuid4(),
            event_type="app.example.SomethingHappenedEvent",
            handler_type="app.example.SendSomethingEmail",
            payload={"email": account.email},
            created_at=datetime.now(UTC),
        )
    )
    await it_session.commit()

    r = await it_client.post(DELETE_ACCOUNT_ENDPOINT, json={"password": account.password})
    assert r.status_code == 204

    # What's left in the outbox is the deletion's own event, waiting for the worker: base's search
    # index sync first (docs/plans/11-search.md, Step 11; Decision 19), then my files' deletion
    # (docs/plans/12-file-storage.md, Step 10), then the confirmation. The waiting email about me is
    # gone.
    it_session.expire_all()
    rows = list((await it_session.scalars(select(OutboxMessage))).all())
    assert [(row.event_type, row.handler_type) for row in rows] == [
        (dotted_path(AccountDeletedEvent), dotted_path(SyncAccountSearchIndex)),
        (dotted_path(AccountDeletedEvent), dotted_path(DeleteAccountFiles)),
        (dotted_path(AccountDeletedEvent), dotted_path(SendAccountDeletedEmail)),
    ]
    assert it_spy_email_sender.sent == []

    # The worker delivers it: the same code its Celery task runs for each relayed outbox row.
    queued = next(row for row in rows if row.handler_type == dotted_path(SendAccountDeletedEmail))
    await _dispatch(queued.event_type, queued.handler_type, queued.payload)
    [sent] = it_spy_email_sender.sent
    assert sent["to_emails"] == [account.email]
    assert sent["subject"] == "Your account was deleted"
