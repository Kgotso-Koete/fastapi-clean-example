from dataclasses import dataclass

from app.base.core.common.events.domain_event import DomainEvent
from app.modules.organizations.core.common.entities.organization import OrganizationId


@dataclass(frozen=True, slots=True, kw_only=True)
class OrganizationUpdatedEvent(DomainEvent):
    """
    Raised when an organization's name or description is updated (UpdateOrganization), so the
    search index can catch up (docs/plans/11-search.md, Step 11; Decision 18; SCH.D4.SY.J1.A1).

    Only the id: the handler reads the organization as it is when it runs (Decision 12).
    """

    organization_id: OrganizationId
