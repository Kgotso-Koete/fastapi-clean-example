from dataclasses import dataclass, field

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.events.domain_event import DomainEvent


@dataclass(frozen=True, slots=True, kw_only=True)
class PasswordResetRequestedEvent(DomainEvent):
    """
    Raised when someone asks to reset the password of an active account (docs/plans/17-security.md,
    Step 4b; SEC.D4.US.J1.A1). The email handler turns it into the email with the reset link.

    It carries the whole reset link, token included (`<PASSWORD_RESET_LINK_URL>#token=...`), because
    the handler has to send it and the database keeps only the token's hash. With Celery on, the
    event waits in `event_outbox` with the link in it: an accepted risk (Decision 70), limited by the
    token working once and expiring after the reset token lifetime.
    """

    user_id: UserId
    username: str
    email: str
    # Never printed: a log line or a traceback that shows the event mustn't give the link away.
    reset_link: str = field(repr=False)
