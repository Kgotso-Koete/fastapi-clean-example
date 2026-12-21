import uuid
from datetime import UTC, datetime
from unittest.mock import ANY, AsyncMock

import pytest

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.events.password_changed import PasswordChangedEvent
from app.modules.notifications.core.common.events.handlers.send_password_changed_email import (
    SendPasswordChangedEmail,
)

# The "your password was changed" email (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D4.SY.J1.A1")

# SendPasswordChangedEmail (docs/plans/17-security.md, Step 4h; Decision 71): whenever an account's
# password changes, its owner is told what changed and when, so a takeover is noticed at once.


def _event() -> PasswordChangedEvent:
    return PasswordChangedEvent(
        occurred_at=datetime(2026, 6, 1, 12, 30, tzinfo=UTC),
        user_id=UserId(uuid.uuid4()),
        username="peter-parker",
        email="peter.parker@dailybugle.com",
    )


def test_dispatch_mode_is_background() -> None:
    # Like every other email: the request that changed the password doesn't wait for it.
    assert SendPasswordChangedEmail.DISPATCH_MODE == "background"


async def test_sends_to_the_accounts_email_only() -> None:
    email_sender = AsyncMock()

    await SendPasswordChangedEmail(email_sender=email_sender).handle(_event())

    email_sender.send.assert_called_once_with(
        to_emails=["peter.parker@dailybugle.com"],
        subject=ANY,
        html_body=ANY,
    )


async def test_says_what_changed_and_when() -> None:
    email_sender = AsyncMock()

    await SendPasswordChangedEmail(email_sender=email_sender).handle(_event())

    html_body = email_sender.send.call_args.kwargs["html_body"]
    assert "peter-parker" in html_body
    assert "password" in html_body
    # When, in UTC, as the invitation email writes its dates.
    assert "2026-06-01 12:30 (UTC)" in html_body


async def test_tells_an_owner_who_didnt_do_it_how_to_get_back_in() -> None:
    email_sender = AsyncMock()

    await SendPasswordChangedEmail(email_sender=email_sender).handle(_event())

    # Every session was logged out with the change, so the owner's way back is a reset link.
    html_body = email_sender.send.call_args.kwargs["html_body"]
    assert "If this wasn't you" in html_body
    assert "reset your password" in html_body
