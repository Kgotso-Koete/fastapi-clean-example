from dataclasses import dataclass

from app.base.core.common.events.domain_event import DomainEvent
from app.modules.organizations.core.common.entities.organization import OrganizationId


@dataclass(frozen=True, slots=True, kw_only=True)
class OrganizationCreatedEvent(DomainEvent):
    """
    Raised when an organization is created (CreateOrganization), so the search index can add it
    (docs/plans/11-search.md, Step 11; Decision 18; SCH.D4.SY.J1.A1).

    Only the id: the handler reads the organization as it is when it runs (Decision 12), so a
    rename or delete that lands first is never undone by an older copy.
    """

    organization_id: OrganizationId
