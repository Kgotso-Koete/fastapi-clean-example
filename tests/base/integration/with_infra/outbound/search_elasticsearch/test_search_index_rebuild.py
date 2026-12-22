"""
Rebuilding a search index while searches are answered (docs/plans/11-search.md, Step 12;
SCH.D4.OP.J1.A2).

rebuild_index() makes a new index under its own name, fills it, refreshes it, then in one request
deletes the old index and points the alias at the new one. Elasticsearch's documentation names
"reindex data without downtime" as a use of aliases but gives no recipe, so these tests check the
order itself: searches through the alias keep answering from the old index while the new one is
filled, and afterwards the alias points at exactly one index holding the new documents.

Elasticsearch only: they run under `make test-docker search=elasticsearch`.
"""

import os
from collections.abc import AsyncIterator

import pytest
from elasticsearch import AsyncElasticsearch
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.search_index_rebuilder import RebuiltIndex
from app.base.core.common.services.user import UserService
from app.base.main.config.loader import load_elasticsearch_settings
from app.base.outbound.adapters.elasticsearch_accounts_index_rebuilder import ElasticsearchAccountsIndexRebuilder
from app.base.outbound.search_elasticsearch.accounts_index import ACCOUNTS_INDEX
from app.base.outbound.search_elasticsearch.client import make_elasticsearch_client
from app.base.outbound.search_elasticsearch.index import create_index, rebuild_index
from tests.base.integration.with_infra.factories import create_user

pytestmark = [
    pytest.mark.story("SCH.D4.OP.J1.A2"),
    pytest.mark.skipif(
        os.environ.get("SEARCH_BACKEND", "postgres") != "elasticsearch",
        reason="runs only under `make test-docker search=elasticsearch`",
    ),
]

ALIAS = ACCOUNTS_INDEX.alias


@pytest.fixture
async def client() -> AsyncIterator[AsyncElasticsearch]:
    settings = load_elasticsearch_settings()
    client = make_elasticsearch_client(
        url=settings.URL,
        username=settings.USERNAME,
        password=settings.PASSWORD,
        request_timeout_s=settings.REQUEST_TIMEOUT_S,
    )
    try:
        # The index as it stands before a rebuild: one old document, searchable through the alias.
        await create_index(client, ACCOUNTS_INDEX)
        await client.index(index=ALIAS, id="old", document={"id": "old", "username": "old-account", "email": "old"})
        await client.indices.refresh(index=ALIAS)
        yield client
    finally:
        await client.close()


async def _ids_through_alias(client: AsyncElasticsearch) -> set[str]:
    response = await client.search(index=ALIAS, query={"match_all": {}})
    return {hit["_id"] for hit in response["hits"]["hits"]}


async def test_searches_answer_from_the_old_index_while_the_new_one_is_filled(client: AsyncElasticsearch) -> None:
    seen_while_filling: set[str] = set()

    async def fill(new_index: str) -> int:
        # The moment the copy runs: the alias must still answer, from the old index.
        seen_while_filling.update(await _ids_through_alias(client))
        await client.index(index=new_index, id="a", document={"id": "a", "username": "tony-stark", "email": "t"})
        await client.index(index=new_index, id="b", document={"id": "b", "username": "peter-parker", "email": "p"})
        return 2

    written = await rebuild_index(client, ACCOUNTS_INDEX, fill)

    assert seen_while_filling == {"old"}
    assert written == 2
    # Searchable at once: the new index was refreshed before the alias moved onto it.
    assert await _ids_through_alias(client) == {"a", "b"}


async def test_afterwards_the_alias_points_at_one_index_and_the_old_one_is_gone(client: AsyncElasticsearch) -> None:
    old_indexes = set((await client.indices.get_alias(name=ALIAS)).keys())

    async def fill(new_index: str) -> int:
        return 0

    await rebuild_index(client, ACCOUNTS_INDEX, fill)

    behind_alias = set((await client.indices.get_alias(name=ALIAS)).keys())
    assert len(behind_alias) == 1
    assert behind_alias.isdisjoint(old_indexes)
    for old in old_indexes:
        assert not await client.indices.exists(index=old)


async def test_the_first_rebuild_needs_no_index_before_it(client: AsyncElasticsearch) -> None:
    # Setting Elasticsearch up for the first time: no alias yet.
    for old in await client.indices.get_alias(name=ALIAS):
        await client.indices.delete(index=old)

    async def fill(new_index: str) -> int:
        await client.index(index=new_index, id="a", document={"id": "a", "username": "tony-stark", "email": "t"})
        return 1

    await rebuild_index(client, ACCOUNTS_INDEX, fill)

    assert await _ids_through_alias(client) == {"a"}


async def test_the_accounts_rebuilder_copies_every_account_and_says_how_many(
    client: AsyncElasticsearch, it_session: AsyncSession, it_user_service: UserService
) -> None:
    accounts = [
        create_user(it_user_service, raw_username="tony-stark", raw_email="tony.stark@starkindustries.com"),
        create_user(it_user_service, raw_username="peter-parker", raw_email="peter.parker@dailybugle.com"),
    ]
    it_session.add_all(accounts)
    await it_session.commit()

    rebuilt = await ElasticsearchAccountsIndexRebuilder(client, it_session).rebuild()

    assert rebuilt == RebuiltIndex(index=ALIAS, documents=2)
    # The old document from before the rebuild is gone with its index.
    assert await _ids_through_alias(client) == {str(account.id_) for account in accounts}


async def test_running_the_accounts_rebuilder_twice_leaves_the_same_documents(
    client: AsyncElasticsearch, it_session: AsyncSession, it_user_service: UserService
) -> None:
    it_session.add(create_user(it_user_service, raw_username="tony-stark", raw_email="tony.stark@starkindustries.com"))
    await it_session.commit()
    sut = ElasticsearchAccountsIndexRebuilder(client, it_session)

    first = await sut.rebuild()
    after_first = await _ids_through_alias(client)
    second = await sut.rebuild()

    assert first == second
    assert await _ids_through_alias(client) == after_first
