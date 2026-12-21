from dataclasses import dataclass

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.events.domain_event import DomainEvent


@dataclass(frozen=True, slots=True, kw_only=True)
class PasswordChangedEvent(DomainEvent):
    """
    Raised whenever an account's password changes (docs/plans/17-security.md, Step 4h; Decision 71;
    SEC.D4.SY.J1.A1): by a reset link, by the user while logged in, or by an admin. The email
    handler turns it into "your password was changed", so an owner whose account was taken over
    hears about it at once, not at their next failed login.

    It never carries the password, or anything that would let someone in.
    """

    user_id: UserId
    username: str
    email: str
