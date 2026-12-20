import logging
from typing import ClassVar, Literal

from app.base.core.common.events.account_deleted import AccountDeletedEvent
from app.base.core.common.ports.email_sender import EmailSender

logger = logging.getLogger(__name__)

DELETED_EMAIL_SUBJECT = "Your account was deleted"

# The username is safe to drop into HTML as-is: Username only allows letters, digits and separators.
DELETED_EMAIL_HTML = """\
<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
  <h1 style="color: #2c3e50;">Your account was deleted</h1>
  <p>Hi {username},</p>
  <p>As you asked, your account was deleted on {deleted_on}, with the personal information it held,
  and every device that was logged in has been logged out.</p>
  <p>If you didn't ask for this, someone who knew your password did: contact support straight away.</p>
  <hr style="border: 1px solid #ecf0f1;">
  <p style="color: #95a5a6; font-size: 12px;">
    This is an automated message. Please do not reply.
  </p>
</body>
</html>
"""


class SendAccountDeletedEmail:
    """
    Confirms an account's deletion to the address it had (docs/plans/17-security.md, Step 5d;
    Decision 80; SEC.D5.US.J1.A3): POPIA's 2025 Regulations ask for a written answer to a deletion
    request (Regulation 3.6). The event carries the address, since the account is gone.
    """

    # Like every other email: the request that deleted the account doesn't wait for it.
    DISPATCH_MODE: ClassVar[Literal["sync", "background"]] = "background"

    def __init__(self, email_sender: EmailSender) -> None:
        self._email_sender = email_sender

    async def handle(self, event: AccountDeletedEvent) -> None:
        # The user's id, not their address, in the log: they asked for their information to go.
        logger.info("Sending account deleted email for user %s", event.user_id)
        await self._email_sender.send(
            to_emails=[event.email],
            subject=DELETED_EMAIL_SUBJECT,
            html_body=DELETED_EMAIL_HTML.format(
                username=event.username,
                # In UTC, written as the other emails write their dates.
                deleted_on=event.occurred_at.strftime("%Y-%m-%d %H:%M") + " (UTC)",
            ),
        )
        logger.info("Account deleted email sent for user %s", event.user_id)
