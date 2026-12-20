import uuid
from datetime import UTC, datetime
from unittest.mock import ANY, AsyncMock

import pytest

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.events.password_reset_requested import PasswordResetRequestedEvent
from app.modules.notifications.core.common.events.handlers.send_password_reset_email import SendPasswordResetEmail

# Resetting a forgotten password by email (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D4.US.J1.A1")

# SendPasswordResetEmail (docs/plans/17-security.md, Step 4b): sends the link RequestPasswordReset
# built to the account's email address. It only sends; the token was made and stored before.

_LINK = "https://app.example.com/reset-password#token=Xq3v9-ExampleTokenFromTheEmailLink_7aQ2LmZ0"


def _event() -> PasswordResetRequestedEvent:
    return PasswordResetRequestedEvent(
        occurred_at=datetime.now(UTC),
        user_id=UserId(uuid.uuid4()),
        username="peter-parker",
        email="peter.parker@dailybugle.com",
        reset_link=_LINK,
    )


def test_dispatch_mode_is_background() -> None:
    # Like the welcome email: the request answers without waiting for the email, which with Celery
    # on also keeps the answer's timing the same whether or not the account exists (Decision 68).
    assert SendPasswordResetEmail.DISPATCH_MODE == "background"


async def test_sends_the_link_to_the_accounts_email_only() -> None:
    email_sender = AsyncMock()

    await SendPasswordResetEmail(email_sender=email_sender).handle(_event())

    email_sender.send.assert_called_once_with(
        to_emails=["peter.parker@dailybugle.com"],
        subject=ANY,
        html_body=ANY,
    )


async def test_the_email_holds_the_link_and_the_username() -> None:
    email_sender = AsyncMock()

    await SendPasswordResetEmail(email_sender=email_sender).handle(_event())

    html_body = email_sender.send.call_args.kwargs["html_body"]
    # As a clickable link, and as text a user can copy if their email app hides links.
    assert f'href="{_LINK}"' in html_body
    assert "peter-parker" in html_body


async def test_the_email_tells_someone_who_didnt_ask_that_nothing_changed() -> None:
    email_sender = AsyncMock()

    await SendPasswordResetEmail(email_sender=email_sender).handle(_event())

    # Anyone can type someone else's email into the form; the owner must know they can ignore it.
    html_body = email_sender.send.call_args.kwargs["html_body"]
    assert "If you didn't ask" in html_body
    assert "nothing has changed" in html_body
