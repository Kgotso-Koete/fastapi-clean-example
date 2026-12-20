import logging
from typing import ClassVar, Literal

from app.base.core.common.events.password_changed import PasswordChangedEvent
from app.base.core.common.ports.email_sender import EmailSender

logger = logging.getLogger(__name__)

# Named CHANGED_..., not PASSWORD_CHANGED_...: ruff's hard-coded-password check (S105) reads any
# constant whose name holds "password" as a password.
CHANGED_EMAIL_SUBJECT = "Your password was changed"

# The username is safe to drop into HTML as-is: Username only allows letters, digits and separators.
CHANGED_EMAIL_HTML = """\
<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
  <h1 style="color: #2c3e50;">Your password was changed</h1>
  <p>Hi {username},</p>
  <p>The password of your account was changed on {changed_on}, and every device that was logged in
  has been logged out.</p>
  <p>If this was you, there's nothing more to do.</p>
  <p>If this wasn't you, reset your password straight away with "Forgot password" on the login page,
  and contact support.</p>
  <hr style="border: 1px solid #ecf0f1;">
  <p style="color: #95a5a6; font-size: 12px;">
    This is an automated message. Please do not reply.
  </p>
</body>
</html>
"""


class SendPasswordChangedEmail:
    """
    Tells an account's owner their password changed (docs/plans/17-security.md, Step 4h; Decision 71;
    SEC.D4.SY.J1.A1), whether by a reset link, by them while logged in, or by an admin. Someone who
    took the account over can't keep it quietly: the owner hears at once.
    """

    # Like every other email: the request that changed the password doesn't wait for it.
    DISPATCH_MODE: ClassVar[Literal["sync", "background"]] = "background"

    def __init__(self, email_sender: EmailSender) -> None:
        self._email_sender = email_sender

    async def handle(self, event: PasswordChangedEvent) -> None:
        logger.info("Sending password changed email to %s", event.email)
        await self._email_sender.send(
            to_emails=[event.email],
            subject=CHANGED_EMAIL_SUBJECT,
            html_body=CHANGED_EMAIL_HTML.format(
                username=event.username,
                # In UTC, written as the invitation email writes its dates.
                changed_on=event.occurred_at.strftime("%Y-%m-%d %H:%M") + " (UTC)",
            ),
        )
        logger.info("Password changed email sent to %s", event.email)
