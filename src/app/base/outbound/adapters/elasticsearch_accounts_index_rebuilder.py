from elasticsearch import AsyncElasticsearch
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.search_index_rebuilder import RebuiltIndex, SearchIndexRebuilder
from app.base.outbound.search_elasticsearch.accounts_index import ACCOUNTS_INDEX, index_all_accounts
from app.base.outbound.search_elasticsearch.index import rebuild_index


class ElasticsearchAccountsIndexRebuilder(SearchIndexRebuilder):
    """
    Base's part in `search reindex` (docs/plans/11-search.md, Step 12; Decision 20;
    SCH.D4.OP.J1.A2): copies every account from Postgres into a new accounts index, then moves the
    alias onto it, so searches answer from the old index until the new one is ready.
    """

    def __init__(self, client: AsyncElasticsearch, session: AsyncSession) -> None:
        self._client = client
        self._session = session

    async def rebuild(self) -> RebuiltIndex:
        async def fill(new_index: str) -> int:
            return await index_all_accounts(self._client, self._session, index=new_index)

        documents = await rebuild_index(self._client, ACCOUNTS_INDEX, fill)
        return RebuiltIndex(index=ACCOUNTS_INDEX.alias, documents=documents)
