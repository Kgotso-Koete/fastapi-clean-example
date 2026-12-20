import uuid
from datetime import UTC, datetime
from unittest.mock import ANY, AsyncMock

import pytest

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.events.account_deleted import AccountDeletedEvent
from app.modules.notifications.core.common.events.handlers.send_account_deleted_email import (
    SendAccountDeletedEmail,
)

# Deleting my account (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A3")

# SendAccountDeletedEmail (docs/plans/17-security.md, Step 5d; Decision 80): the written answer to a
# deletion request that POPIA's 2025 Regulations ask for (Regulation 3.6), sent to the address the
# account had, which the event carries since the account is gone.


def _event() -> AccountDeletedEvent:
    return AccountDeletedEvent(
        occurred_at=datetime(2026, 6, 1, 12, 30, tzinfo=UTC),
        user_id=UserId(uuid.uuid4()),
        username="peter-parker",
        email="peter.parker@dailybugle.com",
    )


def test_dispatch_mode_is_background() -> None:
    # Like every other email: the request that deleted the account doesn't wait for it.
    assert SendAccountDeletedEmail.DISPATCH_MODE == "background"


async def test_sends_to_the_address_the_account_had_only() -> None:
    email_sender = AsyncMock()

    await SendAccountDeletedEmail(email_sender=email_sender).handle(_event())

    email_sender.send.assert_called_once_with(to_emails=["peter.parker@dailybugle.com"], subject=ANY, html_body=ANY)


async def test_says_which_account_went_and_when() -> None:
    email_sender = AsyncMock()

    await SendAccountDeletedEmail(email_sender=email_sender).handle(_event())

    sent = email_sender.send.call_args.kwargs
    assert sent["subject"] == "Your account was deleted"
    assert "peter-parker" in sent["html_body"]
    assert "2026-06-01 12:30 (UTC)" in sent["html_body"]
    # Someone with the password could ask for it, so the owner is told what to do.
    assert "If you didn't ask for this" in sent["html_body"]
