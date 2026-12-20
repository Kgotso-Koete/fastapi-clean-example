from dataclasses import dataclass

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.events.domain_event import DomainEvent


@dataclass(frozen=True, slots=True, kw_only=True)
class MembershipExportRequestedEvent(DomainEvent):
    """
    Raised when a user asks for their memberships export by email
    (RequestMembershipExportEmail; docs/plans/17-security.md, Step 5b-5).
    Its handler, EmailMembershipExport, runs after the request, maybe in the
    Celery worker, where nobody is logged in: so the event names whose rows
    to read and where to send them. Only the rows themselves are read then,
    so the file holds what is stored when it's built.
    """

    user_id: UserId
    # The account's address when the export was asked for: the logged-in
    # caller's own, never one taken from the request.
    email: str
