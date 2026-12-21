import logging

import pytest

from app.base.core.common.ports.email_sender import EmailAttachment
from app.shared.outbound.adapters.console_email_sender import ConsoleEmailSender

# Emailing my data export as an attachment (docs/plans/17-security.md, Step 5b-4; Decision 72;
# docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A1")

# ConsoleEmailSender writes each email to the log instead of sending it (EMAIL_USE_CONSOLE=true,
# the development default). An attachment is shown by its name, type and size only: a data export
# holds personal data, and logs are kept, shipped and read far more widely than a mailbox.


async def test_an_attachment_is_logged_by_name_type_and_size_never_its_contents(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_row = "Avengers,owner,peter@example.com"

    with caplog.at_level(logging.INFO):
        await ConsoleEmailSender().send(
            to_emails=["peter@example.com"],
            subject="Your data export",
            html_body="<p>Attached.</p>",
            attachments=[
                EmailAttachment(filename="memberships.csv", content=secret_row.encode(), mime_type="text/csv"),
            ],
        )

    logged = caplog.text
    assert "memberships.csv" in logged
    assert "text/csv" in logged
    assert f"{len(secret_row.encode())} bytes" in logged
    assert secret_row not in logged
