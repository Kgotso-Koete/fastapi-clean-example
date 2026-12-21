import logging
from collections.abc import Sequence
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import aiosmtplib

from app.base.core.common.ports.email_sender import EmailAttachment

logger = logging.getLogger(__name__)


def _attachment_part(attachment: EmailAttachment) -> MIMEBase:
    """One file as a part of the message: its type, its bytes in base64, and its name."""
    maintype, _, subtype = attachment.mime_type.partition("/")
    part = MIMEBase(maintype, subtype)
    part.set_payload(attachment.content)
    # base64, so any bytes survive mail servers that only carry plain 7-bit text.
    encoders.encode_base64(part)
    # add_header quotes the filename itself, so a name never breaks out of its header.
    part.add_header("Content-Disposition", "attachment", filename=attachment.filename)
    return part


class SmtpEmailSender:
    """
    Sends emails via SMTP. Truly vendor-independent — works with any SMTP provider.
    Switch providers by changing host/port/credentials in env vars. Zero code changes.
    Uses Python's built-in email.mime for message building (no extra dependencies).
    """

    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        from_email: str,
        from_name: str,
        use_tls: bool = True,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._from_email = from_email
        self._from_name = from_name
        self._use_tls = use_tls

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
        # With attachments, "mixed": a body plus files, which mail apps show as an email with
        # attachments (docs/plans/17-security.md, Step 5b-4). Without, "alternative", exactly as
        # every email was built before attachments existed.
        message = MIMEMultipart("mixed" if attachments else "alternative")
        message["From"] = f"{self._from_name} <{self._from_email}>"
        message["To"] = ", ".join(to_emails)
        if cc_emails:
            message["Cc"] = ", ".join(cc_emails)
        message["Subject"] = subject
        message.attach(MIMEText(html_body, "html"))
        for attachment in attachments:
            message.attach(_attachment_part(attachment))

        # bcc_emails are passed only via the SMTP envelope (aiosmtplib's
        # `recipients`), never added as a message header -- a "Bcc" header
        # would defeat the whole point by showing every bcc'd address to
        # every other recipient.
        recipients = [*to_emails, *cc_emails, *bcc_emails]

        logger.info(
            "Sending email via SMTP to=%s cc=%s bcc_count=%d subject=%s host=%s",
            to_emails,
            cc_emails,
            len(bcc_emails),
            subject,
            self._host,
        )
        # Names and sizes only, never contents (Step 5b-4), as ConsoleEmailSender does.
        for attachment in attachments:
            logger.info("Email attachment filename=%s bytes=%d", attachment.filename, len(attachment.content))

        await aiosmtplib.send(
            message,
            recipients=recipients,
            hostname=self._host,
            port=self._port,
            username=self._username,
            password=self._password,
            use_tls=self._use_tls if self._port == 465 else False,
            start_tls=self._use_tls if self._port != 465 else False,
        )

        logger.info("Email sent via SMTP to=%s", to_emails)
