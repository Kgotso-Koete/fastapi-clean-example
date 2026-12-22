"""
Makes the accounts already in Postgres searchable, for route tests that run on both search backends
(docs/plans/11-search.md, Step 10).

Under `make test-docker search=elasticsearch` the routes answer from Elasticsearch's own index, but
these tests put their accounts straight into Postgres. So, on Elasticsearch, this builds a fresh
accounts index and copies every account into it, as the rebuild command does, then refreshes it so
the copies are searchable at once. On Postgres, the default, there is nothing to do.
"""

import os

from elasticsearch import AsyncElasticsearch
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.main.config.loader import load_elasticsearch_settings
from app.base.outbound.search_elasticsearch.accounts_index import ACCOUNTS_INDEX, index_all_accounts
from app.base.outbound.search_elasticsearch.client import make_elasticsearch_client
from app.base.outbound.search_elasticsearch.index import create_index


def _client() -> AsyncElasticsearch:
    settings = load_elasticsearch_settings()
    return make_elasticsearch_client(
        url=settings.URL,
        username=settings.USERNAME,
        password=settings.PASSWORD,
        request_timeout_s=settings.REQUEST_TIMEOUT_S,
    )


async def make_accounts_searchable(session: AsyncSession) -> None:
    if os.environ.get("SEARCH_BACKEND", "postgres") != "elasticsearch":
        return
    client = _client()
    try:
        await create_index(client, ACCOUNTS_INDEX)
        await index_all_accounts(client, session)
        await client.indices.refresh(index=ACCOUNTS_INDEX.alias)
    finally:
        await client.close()


async def refresh_accounts_index() -> None:
    """Makes what the index handler just wrote searchable at once, instead of within Elasticsearch's
    usual second (docs/plans/11-search.md, Step 11). Nothing to do on Postgres."""
    if os.environ.get("SEARCH_BACKEND", "postgres") != "elasticsearch":
        return
    client = _client()
    try:
        await client.indices.refresh(index=ACCOUNTS_INDEX.alias)
    finally:
        await client.close()
