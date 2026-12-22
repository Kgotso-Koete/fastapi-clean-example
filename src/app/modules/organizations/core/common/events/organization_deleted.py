from dataclasses import dataclass

from app.base.core.common.events.domain_event import DomainEvent
from app.modules.organizations.core.common.entities.organization import OrganizationId


@dataclass(frozen=True, slots=True, kw_only=True)
class OrganizationDeletedEvent(DomainEvent):
    """
    Raised when an organization is deleted (DeleteOrganization, or with its last Owner's account),
    so the search index can drop it (docs/plans/11-search.md, Step 11; Decision 18;
    SCH.D4.SY.J1.A1). Search never shows it meanwhile: its rows are read from Postgres
    (Decision 10).
    """

    organization_id: OrganizationId
