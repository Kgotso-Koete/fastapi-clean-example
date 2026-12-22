from dataclasses import dataclass

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.events.domain_event import DomainEvent


@dataclass(frozen=True, slots=True, kw_only=True)
class UserProfileUpdatedEvent(DomainEvent):
    """
    Raised when an account's profile is edited, by its owner (UpdateOwnProfile) or by an admin
    (UpdateUserProfile), so the search index can catch up (docs/plans/11-search.md, Step 11;
    Decision 18; SCH.D4.SY.J1.A1).

    Only the id: by the time a background handler runs, the account may have changed again or been
    deleted, so the handler reads it as it is then (Decision 12), and no personal information sits
    in the outbox row.
    """

    user_id: UserId
