import logging
from typing import ClassVar, Literal

from app.modules.organizations.core.common.events.organization_created import OrganizationCreatedEvent
from app.modules.organizations.core.common.events.organization_deleted import OrganizationDeletedEvent
from app.modules.organizations.core.common.events.organization_updated import OrganizationUpdatedEvent
from app.modules.organizations.core.common.ports.organization_search_index import OrganizationSearchIndex

logger = logging.getLogger(__name__)


class SyncOrganizationSearchIndex:
    """
    Keeps organization search in step with Postgres (docs/plans/11-search.md, Step 11; Decisions 12
    and 18; SCH.D4.SY.J1.A1): whenever an organization is created, updated or deleted (deleted
    with its last Owner's account too), it asks the index to bring that one organization in step.
    Only the id goes along: the index reads the organization as it is when this runs.

    Subscribed in Organizations' own main/module.py: each unit indexes its own data (Decision 19).
    """

    # The request that changed the organization doesn't wait for Elasticsearch; with Celery on,
    # the change reaches the index through the outbox, even after a crash.
    DISPATCH_MODE: ClassVar[Literal["sync", "background"]] = "background"

    def __init__(self, index: OrganizationSearchIndex) -> None:
        self._index = index

    async def handle(
        self, event: OrganizationCreatedEvent | OrganizationUpdatedEvent | OrganizationDeletedEvent
    ) -> None:
        logger.info("Syncing organization %s into the search index", event.organization_id)
        await self._index.sync_organization(event.organization_id)
