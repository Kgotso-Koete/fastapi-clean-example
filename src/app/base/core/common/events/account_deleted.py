from dataclasses import dataclass

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.events.domain_event import DomainEvent


@dataclass(frozen=True, slots=True, kw_only=True)
class AccountDeletedEvent(DomainEvent):
    """
    Raised when a user deletes their own account (DeleteMyAccount; docs/plans/17-security.md,
    Step 5d). Carries what the confirmation email needs, since the account is gone by the time it's
    sent: POPIA's 2025 Regulations ask for a written answer to a deletion request (Regulation 3.6).
    """

    user_id: UserId
    username: str
    email: str
