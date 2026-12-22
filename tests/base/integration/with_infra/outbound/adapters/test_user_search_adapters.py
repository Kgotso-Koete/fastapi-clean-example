import os
from collections.abc import AsyncIterator
from uuid import UUID

import pytest
from elasticsearch import AsyncElasticsearch
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId, UserRole
from app.base.core.common.ports.account_search_index import AccountSearchIndex
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.ports.user_reader import ListUsersQm
from app.base.core.queries.ports.user_search import UserSearch
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.core.queries.query_support.sorting import SortingOrder, SortingParams
from app.base.main.config.loader import load_elasticsearch_settings
from app.base.outbound.adapters.elasticsearch_account_search_index import ElasticsearchAccountSearchIndex
from app.base.outbound.adapters.elasticsearch_user_search import ElasticsearchUserSearch
from app.base.outbound.adapters.postgres_account_search_index import PostgresAccountSearchIndex
from app.base.outbound.adapters.sqla_user_reader import SqlaUserReader
from app.base.outbound.adapters.sqla_user_search import SqlaUserSearch
from app.base.outbound.exceptions import ReaderError, StorageError
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.base.outbound.search_elasticsearch.accounts_index import ACCOUNTS_INDEX, index_all_accounts
from app.base.outbound.search_elasticsearch.client import make_elasticsearch_client
from app.base.outbound.search_elasticsearch.index import create_index
from tests.base.integration.with_infra.factories import create_user

# Finding accounts as I type (docs/plans/user-stories/11-search-user-stories.md).
pytestmark = pytest.mark.story("SCH.D2.AD.J1.A1")

# Account search's adapters against the real stores (docs/plans/11-search.md, Steps 3 and 10). The
# same tests run against whichever backend SEARCH_BACKEND names: SqlaUserSearch by default, and
# ElasticsearchUserSearch under `make test-docker search=elasticsearch`, so "the same search tests
# pass on both backends" (SCH.D4.OP.J1.A1). Every typed word must match the start of a word in the
# username or the email address, where every character that isn't a letter or a digit separates
# words (Decision 6): `tony-stark` is the words tony and stark, `charles.xavier@xmen.org` is
# charles, xavier, xmen and org. The username weighs more than the email address, and equal matches
# are ordered by id (Decisions 8 and 11).

SEARCH_BACKEND = os.environ.get("SEARCH_BACKEND", "postgres")
elasticsearch_only = pytest.mark.skipif(
    SEARCH_BACKEND != "elasticsearch", reason="runs only under `make test-docker search=elasticsearch`"
)

FIRST_PAGE = OffsetPaginationParams(limit=20, offset=0)

# Fixed ids for the three @xmen.org accounts, so the order of a tie can be asserted.
ORORO_ID = UUID("00000000-0000-4000-8000-000000000001")
JEAN_ID = UUID("00000000-0000-4000-8000-000000000002")
CHARLES_ID = UUID("00000000-0000-4000-8000-000000000003")
# peter-parker's, for the tests that change one account and bring the index in step (Step 11).
PETER_ID = UUID("00000000-0000-4000-8000-000000000004")


class SearchUnderTest:
    """
    Hands a test the adapter for SEARCH_BACKEND once its accounts are in Postgres. Elasticsearch
    answers from its own index, so for it every account is first copied in from Postgres, as the
    rebuild command does (index_all_accounts), and the index refreshed, so the copies are searchable
    at once instead of within Elasticsearch's usual second.
    """

    def __init__(self, session: AsyncSession, client: AsyncElasticsearch | None) -> None:
        self._session = session
        self._client = client

    async def adapter(self) -> UserSearch:
        if self._client is None:
            return SqlaUserSearch(self._session)
        await index_all_accounts(self._client, self._session)
        await self._client.indices.refresh(index=ACCOUNTS_INDEX.alias)
        return ElasticsearchUserSearch(self._client, self._session)

    def index(self) -> AccountSearchIndex:
        """The adapter that keeps the index in step with one account (Step 11): it does nothing on
        Postgres, whose own index is kept in the same transaction as the row."""
        if self._client is None:
            return PostgresAccountSearchIndex()
        return ElasticsearchAccountSearchIndex(self._client, self._session)

    async def sync(self, user_id: UUID) -> None:
        """Brings one account in step, then makes the change searchable at once on Elasticsearch."""
        await self.index().sync_account(UserId(user_id))
        if self._client is not None:
            await self._client.indices.refresh(index=ACCOUNTS_INDEX.alias)

    async def has_document(self, user_id: UUID) -> bool:
        """Whether Elasticsearch's index still holds a document for this account."""
        assert self._client is not None
        return bool(await self._client.exists(index=ACCOUNTS_INDEX.alias, id=str(user_id)))


@pytest.fixture
async def search(it_session: AsyncSession) -> AsyncIterator[SearchUnderTest]:
    if SEARCH_BACKEND != "elasticsearch":
        yield SearchUnderTest(it_session, None)
        return
    settings = load_elasticsearch_settings()
    client = make_elasticsearch_client(
        url=settings.URL,
        username=settings.USERNAME,
        password=settings.PASSWORD,
        request_timeout_s=settings.REQUEST_TIMEOUT_S,
    )
    try:
        # A fresh, empty index for every test, as it_db_clean empties the tables.
        await create_index(client, ACCOUNTS_INDEX)
        yield SearchUnderTest(it_session, client)
    finally:
        await client.close()


async def _add_superheroes(it_session: AsyncSession, it_user_service: UserService) -> None:
    """A few of the seeded superheroes, plus two accounts that make the edge cases visible."""
    users = [
        create_user(it_user_service, raw_username="tony-stark", raw_email="tony.stark@starkindustries.com"),
        create_user(
            it_user_service, raw_user_id=PETER_ID, raw_username="peter-parker", raw_email="peter.parker@dailybugle.com"
        ),
        create_user(
            it_user_service, raw_user_id=CHARLES_ID, raw_username="charles-xavier", raw_email="charles.xavier@xmen.org"
        ),
        create_user(it_user_service, raw_user_id=JEAN_ID, raw_username="jean-grey", raw_email="jean.grey@xmen.org"),
        create_user(
            it_user_service, raw_user_id=ORORO_ID, raw_username="ororo-munroe", raw_email="ororo.munroe@xmen.org"
        ),
        # "tony" appears only in her email address, so a username match must rank above her.
        create_user(it_user_service, raw_username="pepper-potts", raw_email="pepper@tonyfans.com"),
        # A deactivated account: the users list shows it, so search must find it too.
        create_user(
            it_user_service,
            raw_username="wade-wilson",
            raw_email="wade.wilson@mercforhire.com",
            role=UserRole.USER,
            is_active=False,
        ),
        # "the" is an English stop word; neither backend may drop it.
        create_user(it_user_service, raw_username="the-hulk", raw_email="bruce.banner@culver.edu"),
    ]
    it_session.add_all(users)
    await it_session.commit()


def _usernames(result: ListUsersQm) -> list[str]:
    return [user.username for user in result["users"]]


async def test_the_first_letters_of_a_username_find_it(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    await _add_superheroes(it_session, it_user_service)
    sut = await search.adapter()

    result = await sut.search_users(SearchQuery("ton"), pagination=FIRST_PAGE)

    assert _usernames(result)[0] == "tony-stark"


async def test_every_word_matches_the_start_of_a_word_in_any_order(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    await _add_superheroes(it_session, it_user_service)
    sut = await search.adapter()

    result = await sut.search_users(SearchQuery("par pet"), pagination=FIRST_PAGE)

    assert _usernames(result) == ["peter-parker"]
    assert result["total"] == 1


async def test_a_word_of_an_email_address_finds_the_accounts_tied_and_ordered_by_id(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    # `xmen` is a word of each address only because "@" and "." separate words (Decision 6). The
    # three match equally, so they come in id order (Decisions 8 and 11).
    await _add_superheroes(it_session, it_user_service)
    sut = await search.adapter()

    result = await sut.search_users(SearchQuery("xmen"), pagination=FIRST_PAGE)

    assert [user.id for user in result["users"]] == [ORORO_ID, JEAN_ID, CHARLES_ID]
    assert result["total"] == 3


async def test_a_username_match_ranks_above_an_email_only_match(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    await _add_superheroes(it_session, it_user_service)
    sut = await search.adapter()

    result = await sut.search_users(SearchQuery("tony"), pagination=FIRST_PAGE)

    assert _usernames(result) == ["tony-stark", "pepper-potts"]


async def test_total_counts_every_match_on_every_page(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    await _add_superheroes(it_session, it_user_service)
    sut = await search.adapter()

    first = await sut.search_users(SearchQuery("xmen"), pagination=OffsetPaginationParams(limit=2, offset=0))
    second = await sut.search_users(SearchQuery("xmen"), pagination=OffsetPaginationParams(limit=2, offset=2))
    past_the_end = await sut.search_users(SearchQuery("xmen"), pagination=OffsetPaginationParams(limit=2, offset=4))

    assert [user.id for user in first["users"]] == [ORORO_ID, JEAN_ID]
    assert [user.id for user in second["users"]] == [CHARLES_ID]
    assert past_the_end["users"] == []
    assert (first["total"], second["total"], past_the_end["total"]) == (3, 3, 3)
    assert (second["limit"], second["offset"]) == (2, 2)


async def test_no_match_is_an_empty_page(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    await _add_superheroes(it_session, it_user_service)
    sut = await search.adapter()

    result = await sut.search_users(SearchQuery("zzzz"), pagination=FIRST_PAGE)

    assert result == {"users": [], "total": 0, "limit": 20, "offset": 0}


async def test_finds_the_same_accounts_with_the_same_fields_as_the_users_list(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    # A search never shows more, or different fields, than the list it narrows: a deactivated
    # account is in the list, so search finds it, and its row is the list's row exactly.
    await _add_superheroes(it_session, it_user_service)
    listed = await SqlaUserReader(it_session).list_users(
        pagination=FIRST_PAGE, sorting=SortingParams(field="username", order=SortingOrder.ASC)
    )
    wade_in_list = next(user for user in listed["users"] if user.username == "wade-wilson")
    sut = await search.adapter()

    result = await sut.search_users(SearchQuery("wade"), pagination=FIRST_PAGE)

    assert result["users"] == [wade_in_list]


async def test_a_common_english_word_still_matches(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    # Neither backend drops stop words: Postgres's `simple` configuration doesn't (Decision 5), and
    # the Elasticsearch analyzers have no stop filter. "the" must still find the-hulk.
    await _add_superheroes(it_session, it_user_service)
    sut = await search.adapter()

    result = await sut.search_users(SearchQuery("the"), pagination=FIRST_PAGE)

    assert _usernames(result) == ["the-hulk"]


@pytest.mark.story("SCH.D4.SY.J1.A1")
async def test_a_renamed_account_once_synced_is_found_by_its_new_name_only(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    # Without the sync, Elasticsearch would still hold peter-parker: "spider" would find nothing,
    # and "peter" would show the renamed row (Step 11; Decision 18). The email changes too, since
    # "peter" would otherwise still match the start of peter.parker@dailybugle.com.
    await _add_superheroes(it_session, it_user_service)
    sut = await search.adapter()
    await it_session.execute(
        update(users_table)
        .where(users_table.c.id == PETER_ID)
        .values(username="spider-man", email="spidey@example.com")
    )
    await it_session.commit()

    await search.sync(PETER_ID)

    assert _usernames(await sut.search_users(SearchQuery("spider"), pagination=FIRST_PAGE)) == ["spider-man"]
    assert (await sut.search_users(SearchQuery("peter"), pagination=FIRST_PAGE))["users"] == []


@pytest.mark.story("SCH.D4.SY.J1.A1")
async def test_an_account_added_after_the_index_was_built_once_synced_is_found(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    await _add_superheroes(it_session, it_user_service)
    sut = await search.adapter()
    scott = create_user(it_user_service, raw_username="scott-summers", raw_email="scott.summers@xmen.org")
    it_session.add(scott)
    await it_session.commit()

    await search.sync(scott.id_)

    assert _usernames(await sut.search_users(SearchQuery("scott"), pagination=FIRST_PAGE)) == ["scott-summers"]


@pytest.mark.story("SCH.D4.SY.J1.A1")
@elasticsearch_only
async def test_a_deleted_account_once_synced_leaves_no_document_in_the_index(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    # Search already hides it (Decision 10); the sync also takes its username and email address out
    # of Elasticsearch, so a deleted account's personal information doesn't linger there.
    await _add_superheroes(it_session, it_user_service)
    await search.adapter()
    assert await search.has_document(PETER_ID)
    await it_session.execute(delete(users_table).where(users_table.c.id == PETER_ID))
    await it_session.commit()

    await search.sync(PETER_ID)

    assert not await search.has_document(PETER_ID)


@pytest.mark.story("SCH.D4.SY.J1.A1")
@elasticsearch_only
async def test_an_unreachable_elasticsearch_during_a_sync_is_a_storage_error(it_session: AsyncSession) -> None:
    # Raised, so the worker's task retries it with Celery on; with Celery off, the dispatcher logs
    # it instead of failing the saved change (docs/plans/11-search.md, Decision 21).
    client = make_elasticsearch_client(url="http://127.0.0.1:1", username="elastic", password="", request_timeout_s=1)
    try:
        sut = ElasticsearchAccountSearchIndex(client, it_session)

        with pytest.raises(StorageError):
            await sut.sync_account(UserId(PETER_ID))
    finally:
        await client.close()


@elasticsearch_only
async def test_an_account_gone_from_postgres_but_still_in_the_index_is_never_shown(
    it_session: AsyncSession, it_user_service: UserService, search: SearchUnderTest
) -> None:
    # The rows come from Postgres, the index only says which ids match (Decision 10), so a document
    # left behind in the index shows nothing.
    await _add_superheroes(it_session, it_user_service)
    sut = await search.adapter()
    await it_session.execute(delete(users_table).where(users_table.c.username == "peter-parker"))
    await it_session.commit()

    result = await sut.search_users(SearchQuery("peter"), pagination=FIRST_PAGE)

    assert result["users"] == []


@elasticsearch_only
async def test_an_unreachable_elasticsearch_is_a_reader_error(it_session: AsyncSession) -> None:
    # ReaderError is what the search routes answer with 503 (Decision 15). Nothing listens on port 1
    # here, so the connection is refused at once.
    client = make_elasticsearch_client(url="http://127.0.0.1:1", username="elastic", password="", request_timeout_s=1)
    try:
        sut = ElasticsearchUserSearch(client, it_session)

        with pytest.raises(ReaderError):
            await sut.search_users(SearchQuery("tony"), pagination=FIRST_PAGE)
    finally:
        await client.close()
