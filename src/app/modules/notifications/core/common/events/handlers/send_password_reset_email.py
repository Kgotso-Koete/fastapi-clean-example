import logging
from typing import ClassVar, Literal

from app.base.core.common.events.password_reset_requested import PasswordResetRequestedEvent
from app.base.core.common.ports.email_sender import EmailSender

logger = logging.getLogger(__name__)

# Named RESET_..., not PASSWORD_RESET_...: ruff's hard-coded-password check (S105) reads any constant
# whose name holds "password" as a password.
RESET_EMAIL_SUBJECT = "Reset your password"

# The link appears twice: as a button-like link, and as plain text for email apps that hide links.
# The username is safe to drop into HTML as-is: Username only allows letters, digits and separators.
# The link is built by RequestPasswordReset from a setting and a token of URL-safe characters only.
RESET_EMAIL_HTML = """\
<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
  <h1 style="color: #2c3e50;">Reset your password</h1>
  <p>Hi {username},</p>
  <p>Someone asked to reset the password of your account. To choose a new one, open this link:</p>
  <p><a href="{reset_link}">Choose a new password</a></p>
  <p>Or copy this address into your browser:<br>{reset_link}</p>
  <p>The link works once, and only for a short while.</p>
  <p>If you didn't ask for this, you can ignore this email: nothing has changed, and your password
  still works.</p>
  <hr style="border: 1px solid #ecf0f1;">
  <p style="color: #95a5a6; font-size: 12px;">
    This is an automated message. Please do not reply.
  </p>
</body>
</html>
"""


class SendPasswordResetEmail:
    """
    Sends the password-reset link (docs/plans/17-security.md, Step 4b; SEC.D4.US.J1.A1).

    It only sends: RequestPasswordReset already made the token, stored its hash and built the link,
    which the event carries (Decision 70).
    """

    # Like SendWelcomeEmail: the request answers without waiting for the email. With Celery on, the
    # answer also takes about the same time whether or not the account exists; with it off, the
    # email is sent inline and the timing gap is an accepted risk (Decision 68).
    DISPATCH_MODE: ClassVar[Literal["sync", "background"]] = "background"

    def __init__(self, email_sender: EmailSender) -> None:
        self._email_sender = email_sender

    async def handle(self, event: PasswordResetRequestedEvent) -> None:
        # Logged without the link: whoever reads the logs mustn't be able to use it.
        logger.info("Sending password reset email to %s", event.email)
        await self._email_sender.send(
            to_emails=[event.email],
            subject=RESET_EMAIL_SUBJECT,
            html_body=RESET_EMAIL_HTML.format(username=event.username, reset_link=event.reset_link),
        )
        logger.info("Password reset email sent to %s", event.email)
