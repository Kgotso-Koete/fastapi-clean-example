import logging

from elasticsearch import ApiError, AsyncElasticsearch, NotFoundError, TransportError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.outbound.exceptions import StorageError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.ports.organization_search_index import OrganizationSearchIndex
from app.modules.organizations.outbound.persistence_sqla.mappings.organization import organizations_table
from app.modules.organizations.outbound.search_elasticsearch.organizations_index import (
    ORGANIZATION_DOCUMENT_COLUMNS,
    ORGANIZATIONS_INDEX,
    organization_document,
)

logger = logging.getLogger(__name__)


class ElasticsearchOrganizationSearchIndex(OrganizationSearchIndex):
    """
    Brings one organization's document in step with Postgres (docs/plans/11-search.md, Step 11;
    Decisions 12 and 18; SCH.D4.SY.J1.A1), like base's ElasticsearchAccountSearchIndex: there, its
    document is written; gone, its document is deleted.
    """

    def __init__(self, client: AsyncElasticsearch, session: AsyncSession) -> None:
        self._client = client
        self._session = session

    async def sync_organization(self, organization_id: OrganizationId) -> None:
        row = (
            await self._session.execute(
                select(*ORGANIZATION_DOCUMENT_COLUMNS).where(organizations_table.c.id == organization_id)
            )
        ).one_or_none()
        try:
            if row is not None:
                await self._client.index(
                    index=ORGANIZATIONS_INDEX.alias, id=str(organization_id), document=organization_document(row)
                )
            else:
                await self._delete(organization_id)
        except (ApiError, TransportError) as e:
            # Raised (Decision 21): with Celery on, the worker's task retries it; with Celery off,
            # the dispatcher logs it rather than failing the saved change. `search reindex` repairs
            # anything a longer outage leaves behind (Step 12).
            logger.warning("Organization search index: could not sync organization %s: %s", organization_id, e)
            raise StorageError from e

    async def _delete(self, organization_id: OrganizationId) -> None:
        try:
            await self._client.delete(index=ORGANIZATIONS_INDEX.alias, id=str(organization_id))
        except NotFoundError:
            # Never indexed, or already deleted by an earlier event: nothing to do.
            return
