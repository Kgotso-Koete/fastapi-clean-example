import logging
from collections.abc import Sequence

from app.base.core.common.ports.email_sender import EmailAttachment

logger = logging.getLogger(__name__)


class ConsoleEmailSender:
    """Logs emails to console instead of sending them. For development and testing."""

    async def send(
        self,
        *,
        to_emails: Sequence[str],
        subject: str,
        html_body: str,
        cc_emails: Sequence[str] = (),
        bcc_emails: Sequence[str] = (),
        attachments: Sequence[EmailAttachment] = (),
    ) -> None:
        logger.info(
            "EMAIL [to=%s] [cc=%s] [bcc=%s] [subject=%s]\n%s",
            to_emails,
            cc_emails,
            bcc_emails,
            subject,
            html_body,
        )
        # Each attachment by name, type and size only (docs/plans/17-security.md, Step 5b-4): a
        # data export holds personal data, and logs are kept and read far more widely than a
        # mailbox, so its contents never go in one.
        for attachment in attachments:
            logger.info(
                "EMAIL ATTACHMENT [filename=%s] [type=%s] [%d bytes]",
                attachment.filename,
                attachment.mime_type,
                len(attachment.content),
            )
