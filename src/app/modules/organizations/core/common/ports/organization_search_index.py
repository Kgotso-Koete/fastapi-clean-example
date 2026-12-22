"""
The organization search index, as the handler that keeps it in step sees it
(docs/plans/11-search.md, Step 11; Decision 18; SCH.D4.SY.J1.A1).

One method for every kind of change, like base's AccountSearchIndex: bring this one organization's
entry in step with Postgres. The adapter reads it as it is now; there, it writes the entry, and
gone, it drops it. On Postgres there is nothing to do: its search index is kept by Postgres itself,
in the same transaction as the row (Step 5).
"""

from abc import abstractmethod
from typing import Protocol

from app.modules.organizations.core.common.entities.organization import OrganizationId


class OrganizationSearchIndex(Protocol):
    @abstractmethod
    async def sync_organization(self, organization_id: OrganizationId) -> None: ...
