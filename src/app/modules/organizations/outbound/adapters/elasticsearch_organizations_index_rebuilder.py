from elasticsearch import AsyncElasticsearch
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.search_index_rebuilder import RebuiltIndex, SearchIndexRebuilder
from app.base.outbound.search_elasticsearch.index import rebuild_index
from app.modules.organizations.outbound.search_elasticsearch.organizations_index import (
    ORGANIZATIONS_INDEX,
    index_all_organizations,
)


class ElasticsearchOrganizationsIndexRebuilder(SearchIndexRebuilder):
    """
    Organizations' part in `search reindex` (docs/plans/11-search.md, Step 12; Decision 20;
    SCH.D4.OP.J1.A2), listed in main/module.py's SEARCH_INDEX_REBUILDERS: copies every organization
    from Postgres into a new organizations index, then moves the alias onto it.
    """

    def __init__(self, client: AsyncElasticsearch, session: AsyncSession) -> None:
        self._client = client
        self._session = session

    async def rebuild(self) -> RebuiltIndex:
        async def fill(new_index: str) -> int:
            return await index_all_organizations(self._client, self._session, index=new_index)

        documents = await rebuild_index(self._client, ORGANIZATIONS_INDEX, fill)
        return RebuiltIndex(index=ORGANIZATIONS_INDEX.alias, documents=documents)
