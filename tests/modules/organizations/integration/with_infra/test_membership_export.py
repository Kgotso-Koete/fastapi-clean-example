import csv
import io
from collections.abc import Sequence

import httpx2
import pytest
from dishka import Provider, Scope
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.ports.email_sender import EmailSender
from app.base.core.common.services.user import UserService
from app.base.main.worker.tasks import _dispatch
from app.base.outbound.adapters.event_serialization import dotted_path
from app.base.outbound.adapters.outbox_message import OutboxMessage
from app.base.outbound.persistence_sqla.mappings.outbox_message import event_outbox_table
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.common.events.handlers.email_membership_export import EmailMembershipExport
from tests.base.integration.with_infra.csrf import CSRF_HEADER
from tests.base.integration.with_infra.spy_email_sender import SpyEmailSender
from tests.modules.organizations.integration.with_infra.constants import ORGANIZATIONS_ENDPOINT
from tests.modules.organizations.integration.with_infra.helpers import (
    add_membership,
    create_organization_as,
    log_in,
    new_account,
)

# Downloading my data (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A1")


@pytest.fixture
def it_spy_email_sender() -> SpyEmailSender:
    return SpyEmailSender()


@pytest.fixture
def it_di_overrides(it_spy_email_sender: SpyEmailSender) -> Sequence[Provider]:
    # Emails go to the spy, so the emailed export's tests can read the attachment.
    provider = Provider()
    provider.provide(lambda: it_spy_email_sender, provides=EmailSender, scope=Scope.APP)
    return (provider,)


# GET /organizations/memberships/export/ end to end (docs/plans/17-security.md, Step 5b-2;
# Decision 72): every membership row of the caller's as a CSV download, through the real HTTP
# stack, DI container and Postgres. The reader's SQL is tested in test_sqla_organization_reader.py,
# the paging in the query's unit tests and the CSV format in base's test_csv_export.py; these tests
# prove the wiring, the download's headers and who can call it.

EXPORT_ENDPOINT = f"{ORGANIZATIONS_ENDPOINT}memberships/export/"

# The file's columns, pinned here as a user's spreadsheet sees them.
HEADER = [
    "membership_id",
    "organization_id",
    "organization_name",
    "role",
    "invited_by_username",
    "invited_at",
    "accepted_at",
    "expires_at",
]


def _rows(text: str) -> list[dict[str, str]]:
    # Read the download the way a spreadsheet or a script would; the header line must come first.
    reader = csv.reader(io.StringIO(text))
    assert next(reader) == HEADER
    return [dict(zip(HEADER, row, strict=True)) for row in reader]


async def test_my_memberships_download_as_a_csv_file(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    caller = await new_account(it_session, it_user_service)
    other_owner = await new_account(it_session, it_user_service)
    # The caller's own organization (an accepted owner row), then a pending invitation elsewhere.
    own_organization_id = await create_organization_as(it_client, caller)
    other_organization_id = await create_organization_as(it_client, other_owner)
    await add_membership(it_session, other_organization_id, caller, OrganizationRole.MEMBER, accepted=False)
    await log_in(it_client, caller)

    r = await it_client.get(EXPORT_ENDPOINT)

    assert r.status_code == 200
    assert r.headers["content-type"] == "text/csv; charset=utf-8"
    # attachment: a browser or Postman saves the file instead of showing it.
    assert r.headers["content-disposition"] == 'attachment; filename="memberships.csv"'
    rows = _rows(r.text)
    # Two rows, oldest first. other_owner's own owner row is theirs, so it isn't here.
    assert [(row["organization_id"], row["role"]) for row in rows] == [
        (str(own_organization_id), "owner"),
        (str(other_organization_id), "member"),
    ]
    owner_row, invitation_row = rows
    assert owner_row["organization_name"] == "Avengers"
    assert owner_row["invited_by_username"] == caller.username
    # Accepted: accepted_at set, no expiry. Pending: the reverse.
    assert owner_row["accepted_at"] != ""
    assert owner_row["expires_at"] == ""
    assert invitation_row["accepted_at"] == ""
    assert invitation_row["expires_at"] != ""


async def test_a_user_with_no_memberships_gets_the_header_line_alone(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    caller = await new_account(it_session, it_user_service)
    await log_in(it_client, caller)

    r = await it_client.get(EXPORT_ENDPOINT)

    assert r.status_code == 200
    assert _rows(r.text) == []


async def test_the_export_returns_401_when_not_authenticated(it_client: httpx2.AsyncClient) -> None:
    r = await it_client.get(EXPORT_ENDPOINT)

    assert r.status_code == 401


# --- POST /organizations/memberships/export/email/ (Step 5b-5; Decisions 73, 75 and 76) ---------
# The same file, emailed to the account's own address by a background handler: the route answers
# 202 at once. The test stack runs with CELERY_ENABLED=true, so the request leaves an outbox row,
# and each test runs the worker's own delivery code (_dispatch) on it, as the password-reset
# journey does.

EMAIL_EXPORT_ENDPOINT = f"{EXPORT_ENDPOINT}email/"


async def _queued_exports(it_session: AsyncSession) -> list[OutboxMessage]:
    """The outbox rows waiting for EmailMembershipExport, read fresh from Postgres."""
    it_session.expire_all()
    result = await it_session.scalars(
        select(OutboxMessage).where(event_outbox_table.c.handler_type == dotted_path(EmailMembershipExport)),
    )
    return list(result)


async def test_asking_by_email_answers_202_and_sends_nothing_yet(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_spy_email_sender: SpyEmailSender,
) -> None:
    caller = await new_account(it_session, it_user_service)
    await log_in(it_client, caller)

    r = await it_client.post(EMAIL_EXPORT_ENDPOINT)

    # 202 Accepted: the export is on its way, not done. One outbox row waits for the worker.
    assert r.status_code == 202
    assert len(await _queued_exports(it_session)) == 1
    assert it_spy_email_sender.sent == []


async def test_the_whole_journey_from_asking_to_the_csv_in_my_inbox(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_spy_email_sender: SpyEmailSender,
) -> None:
    # The journey test for the emailed export (AGENTS.md 6.1): every step through the real stack,
    # with the worker's own delivery code in the middle.
    caller = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, caller)

    # 1. The user asks for their export by email.
    r = await it_client.post(EMAIL_EXPORT_ENDPOINT)
    assert r.status_code == 202

    # 2. The worker delivers it: the same code its Celery task runs for each relayed outbox row.
    [queued] = await _queued_exports(it_session)
    await _dispatch(queued.event_type, queued.handler_type, queued.payload)

    # 3. One email, to the account's own address, with memberships.csv attached: the same file the
    # download gives, holding the user's one membership.
    [sent] = it_spy_email_sender.sent
    assert sent["to_emails"] == [caller.email]
    [attachment] = sent["attachments"]
    assert (attachment.filename, attachment.mime_type) == ("memberships.csv", "text/csv")
    rows = _rows(attachment.content.decode("utf-8"))
    assert [(row["organization_id"], row["role"]) for row in rows] == [(str(organization_id), "owner")]


async def test_asking_by_email_without_the_csrf_token_is_refused_and_queues_nothing(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # Why the email delivery is a POST (Decision 75): a page on another site can make a logged-in
    # browser send a request with the user's cookie, but not with the X-CSRF-Token header. A blank
    # header stands in for that forged request.
    caller = await new_account(it_session, it_user_service)
    await log_in(it_client, caller)

    r = await it_client.post(EMAIL_EXPORT_ENDPOINT, headers={CSRF_HEADER: ""})

    assert r.status_code == 403
    assert await _queued_exports(it_session) == []


async def test_asking_by_email_returns_401_when_not_authenticated(it_client: httpx2.AsyncClient) -> None:
    r = await it_client.post(EMAIL_EXPORT_ENDPOINT)

    assert r.status_code == 401
