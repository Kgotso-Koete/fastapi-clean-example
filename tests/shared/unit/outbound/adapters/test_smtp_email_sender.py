from email.message import Message
from typing import Any

import pytest

from app.base.core.common.ports.email_sender import EmailAttachment
from app.shared.outbound.adapters.smtp_email_sender import SmtpEmailSender

# Emailing my data export as an attachment (docs/plans/17-security.md, Step 5b-4; Decision 72;
# docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A1")

# SmtpEmailSender builds the message with Python's own email package and hands it to
# aiosmtplib.send. These tests replace aiosmtplib.send with a stand-in that keeps the message, so
# what would go to the SMTP server can be read without one.


class _CapturedSend:
    """Stands in for aiosmtplib.send: keeps the message and the envelope recipients."""

    def __init__(self) -> None:
        self.message: Message | None = None
        self.recipients: list[str] = []

    async def __call__(self, message: Message, *, recipients: list[str], **_: Any) -> None:
        self.message = message
        self.recipients = recipients


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch) -> _CapturedSend:
    stand_in = _CapturedSend()
    # The adapter looks up aiosmtplib.send each time it sends, so replacing it on the aiosmtplib
    # module is enough; monkeypatch puts the real one back after the test.
    monkeypatch.setattr("aiosmtplib.send", stand_in)
    return stand_in


def _parts(message: Message | None) -> list[Message]:
    """The parts of a captured multipart message, each one a message of its own."""
    assert message is not None
    payload = message.get_payload()
    assert isinstance(payload, list)
    # A multipart message's parts are messages; the email package's types also allow plain text,
    # so this narrows them for the checks below.
    return [part for part in payload if isinstance(part, Message)]


def _sender() -> SmtpEmailSender:
    return SmtpEmailSender(
        host="smtp.example.com",
        port=587,
        username="user",
        password="secret",
        from_email="noreply@example.com",
        from_name="Example",
    )


async def test_an_email_without_attachments_keeps_its_shape(captured: _CapturedSend) -> None:
    # Every email sent before attachments existed: one HTML part, in a multipart/alternative.
    await _sender().send(to_emails=["peter@example.com"], subject="Hello", html_body="<p>Hi</p>")

    assert captured.message is not None
    assert captured.message.get_content_type() == "multipart/alternative"
    assert [part.get_content_type() for part in _parts(captured.message)] == ["text/html"]


async def test_an_attachment_travels_as_a_named_file_beside_the_html_body(captured: _CapturedSend) -> None:
    csv_bytes = b"organization,role\r\nAvengers,owner\r\n"

    await _sender().send(
        to_emails=["peter@example.com"],
        subject="Your data export",
        html_body="<p>Attached.</p>",
        attachments=[EmailAttachment(filename="memberships.csv", content=csv_bytes, mime_type="text/csv")],
    )

    assert captured.message is not None
    # multipart/mixed: a body and files, which is what mail apps show as "an email with an attachment".
    assert captured.message.get_content_type() == "multipart/mixed"
    body, attachment = _parts(captured.message)
    assert body.get_content_type() == "text/html"
    assert attachment.get_content_type() == "text/csv"
    assert attachment.get_content_disposition() == "attachment"
    assert attachment.get_filename() == "memberships.csv"
    # The file arrives byte for byte as it was given.
    assert attachment.get_payload(decode=True) == csv_bytes
    assert captured.recipients == ["peter@example.com"]
