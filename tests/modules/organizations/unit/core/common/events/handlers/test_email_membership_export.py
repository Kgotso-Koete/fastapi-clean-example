import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.ports.email_sender import EmailAttachment
from app.modules.organizations.core.common.events.handlers.email_membership_export import EmailMembershipExport
from app.modules.organizations.core.common.events.membership_export_requested import MembershipExportRequestedEvent
from tests.modules.organizations.unit.core.common.membership_export_factories import (
    FakeMembershipExportReader,
    export_row,
)

# Emailing my data export (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A1")

# EmailMembershipExport (docs/plans/17-security.md, Step 5b-5; Decisions 72, 73 and 76): builds
# the same CSV the download streams, for the user the event names, and emails it to the address
# the event carries as memberships.csv.

_EMAIL = "peter.parker@dailybugle.com"


def _event(user_id: UserId) -> MembershipExportRequestedEvent:
    return MembershipExportRequestedEvent(
        occurred_at=datetime(2026, 6, 1, 12, 30, tzinfo=UTC),
        user_id=user_id,
        email=_EMAIL,
    )


def test_dispatch_mode_is_background() -> None:
    # The request answers 202 at once; with CELERY_ENABLED=true the worker builds the CSV
    # (Decision 73), and with it off the handler runs inline, as every background handler does.
    assert EmailMembershipExport.DISPATCH_MODE == "background"


async def test_emails_the_events_user_their_rows_as_a_csv_attachment() -> None:
    user_id = UserId(uuid.uuid4())
    row = export_row(organization_name="Avengers")
    reader = FakeMembershipExportReader([row])
    email_sender = AsyncMock()

    await EmailMembershipExport(membership_export_reader=reader, email_sender=email_sender).handle(_event(user_id))

    # Whose rows: the event's user's, not anyone logged in (there's no request here).
    assert {call[0] for call in reader.calls} == {user_id}
    email_sender.send.assert_called_once()
    sent = email_sender.send.call_args.kwargs
    assert sent["to_emails"] == [_EMAIL]
    [attachment] = sent["attachments"]
    assert isinstance(attachment, EmailAttachment)
    assert (attachment.filename, attachment.mime_type) == ("memberships.csv", "text/csv")
    # The same file the download streams: the header line, then the row, in UTF-8.
    lines = attachment.content.decode("utf-8").split("\r\n")
    assert lines[0] == (
        "membership_id,organization_id,organization_name,role,invited_by_username,invited_at,accepted_at,expires_at"
    )
    assert lines[1].startswith(f"{row['membership_id']},{row['organization_id']},Avengers,member,")


async def test_the_email_says_what_is_attached_and_what_to_do_if_it_was_not_asked_for() -> None:
    email_sender = AsyncMock()

    await EmailMembershipExport(
        membership_export_reader=FakeMembershipExportReader([]),
        email_sender=email_sender,
    ).handle(_event(UserId(uuid.uuid4())))

    sent = email_sender.send.call_args.kwargs
    assert "export" in sent["subject"].lower()
    # Someone holding the account's session could ask for it, so the owner is told what to do.
    assert "memberships.csv" in sent["html_body"]
    assert "If you didn't ask for this" in sent["html_body"]
