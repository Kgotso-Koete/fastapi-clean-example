from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.ports.organization_search_index import OrganizationSearchIndex


class PostgresOrganizationSearchIndex(OrganizationSearchIndex):
    """
    Organization search on Postgres needs no syncing (docs/plans/11-search.md, Step 11; Decision
    18): its search index, ix_organizations_search, is kept by Postgres itself, in the same
    transaction as the row (Step 5). So the handler's call does nothing here.
    """

    async def sync_organization(self, organization_id: OrganizationId) -> None:
        return None
