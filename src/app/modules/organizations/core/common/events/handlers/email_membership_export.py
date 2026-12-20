"""
Emails a user their memberships export as a CSV attachment (docs/plans/17-security.md, Step 5b-5;
Decisions 72, 73 and 76; SEC.D5.US.J1.A1, POPIA s23).

In Organizations, not Notifications: the email is a delivery of Organizations' own data, built
from rows only Organizations can read (Decision 76), so removing the module removes its export.
"""

import logging
from typing import ClassVar, Literal

from app.base.core.common.csv_export import csv_text
from app.base.core.common.ports.email_sender import EmailAttachment, EmailSender
from app.modules.organizations.core.common.events.membership_export_requested import MembershipExportRequestedEvent
from app.modules.organizations.core.common.membership_export import (
    EXPORT_FILENAME,
    MEMBERSHIP_EXPORT_HEADER,
    membership_export_pages,
)
from app.modules.organizations.core.common.ports.membership_export_reader import MembershipExportReader

logger = logging.getLogger(__name__)

EXPORT_EMAIL_SUBJECT = "Your organization memberships export"

# Someone holding the account's login session could ask for this, so the owner is told what to do
# if they didn't; the file itself only ever goes to the account's own address.
EXPORT_EMAIL_HTML = """\
<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
  <h1 style="color: #2c3e50;">Your organization memberships export</h1>
  <p>As you asked, attached is {filename}: every organization membership and invitation
  of yours, accepted, pending or expired, one per row.</p>
  <p>It opens in any spreadsheet app.</p>
  <p>If you didn't ask for this, someone may be using your account: log out of every device
  and change your password.</p>
  <hr style="border: 1px solid #ecf0f1;">
  <p style="color: #95a5a6; font-size: 12px;">
    This is an automated message. Please do not reply.
  </p>
</body>
</html>
"""


class EmailMembershipExport:
    # The request answers 202 at once: with CELERY_ENABLED=true the worker builds the CSV, and with
    # it off this runs inline, as every background handler does (Decision 73).
    DISPATCH_MODE: ClassVar[Literal["sync", "background"]] = "background"

    def __init__(self, membership_export_reader: MembershipExportReader, email_sender: EmailSender) -> None:
        self._membership_export_reader = membership_export_reader
        self._email_sender = email_sender

    async def handle(self, event: MembershipExportRequestedEvent) -> None:
        # The address is left out of the logs, as the other handlers leave out the file's contents.
        logger.info("Emailing a memberships export for user %s", event.user_id)
        # The same rows and columns the download streams, joined into one text: an attachment is
        # sent whole. Email providers cap attachments at about 10 to 25 MB (Decision 72's
        # accepted risk), far beyond one user's memberships.
        pages = membership_export_pages(self._membership_export_reader, event.user_id)
        text = await csv_text(MEMBERSHIP_EXPORT_HEADER, pages)
        attachment = EmailAttachment(filename=EXPORT_FILENAME, content=text.encode("utf-8"), mime_type="text/csv")
        await self._email_sender.send(
            to_emails=[event.email],
            subject=EXPORT_EMAIL_SUBJECT,
            html_body=EXPORT_EMAIL_HTML.format(filename=EXPORT_FILENAME),
            attachments=[attachment],
        )
        logger.info("Memberships export emailed for user %s", event.user_id)
