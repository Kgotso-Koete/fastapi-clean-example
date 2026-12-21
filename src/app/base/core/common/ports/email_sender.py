from abc import abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True, kw_only=True)
class EmailAttachment:
    """
    A file sent with an email (docs/plans/17-security.md, Step 5b-4), such as a user's data
    export (Decision 72). The filename is chosen by the code, never by a request.
    """

    filename: str  # what the mail app shows and saves it as, e.g. "memberships.csv"
    content: bytes  # the file itself, byte for byte
    mime_type: str  # what kind of file it is, e.g. "text/csv"


class EmailSender(Protocol):
    """Port for sending emails. Implementations may use SMTP, console logging, etc."""

    @abstractmethod
    async def send(
        self,
        *,
        to_emails: Sequence[str],
        subject: str,
        html_body: str,
        cc_emails: Sequence[str] = (),
        bcc_emails: Sequence[str] = (),
        # Added by docs/plans/17-security.md, Step 5b-4; empty for every email sent before it.
        attachments: Sequence[EmailAttachment] = (),
    ) -> None: ...
