"""
Search's bindings (docs/plans/11-search.md, Steps 4, 10 and 11; SCH.D2.AD.J1.A1, SCH.D4.OP.J1.A1
and SCH.D4.SY.J1.A1).

Providers of their own, like PasswordResetProvider, rather than lines in the original author's
CoreProvider: deleting this file and its lines in the provider lists removes search's wiring.

- SearchBackendProvider is shared by the web app, the CLI and the worker: the backend
  SEARCH_BACKEND names, the one Elasticsearch client the process shares, and what keeps the account
  index in step, since its handler runs wherever an account changes or a background task runs. It
  also hands the organizations module what it needs to choose its own adapters.
- SearchProvider is the web app's alone: account search itself, behind an admin's login.
- SearchReindexProvider is the CLI's alone: `search reindex` (Step 12).
"""

from collections.abc import AsyncIterator, Sequence

from dishka import AsyncContainer, Provider, Scope, provide
from elasticsearch import AsyncElasticsearch
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.search_index_rebuilder import SearchIndexRebuilders
from app.base.core.commands.rebuild_search_indexes import RebuildSearchIndexes
from app.base.core.common.events.handlers.sync_account_search_index import SyncAccountSearchIndex
from app.base.core.common.ports.account_search_index import AccountSearchIndex
from app.base.core.queries.ports.user_search import UserSearch
from app.base.core.queries.search_users import SearchUsers
from app.base.main.config.settings import ElasticsearchSettings, SearchSettings
from app.base.main.modules import UNITS, Unit, collect_search_index_rebuilders
from app.base.outbound.adapters.elasticsearch_account_search_index import ElasticsearchAccountSearchIndex
from app.base.outbound.adapters.elasticsearch_accounts_index_rebuilder import ElasticsearchAccountsIndexRebuilder
from app.base.outbound.adapters.elasticsearch_user_search import ElasticsearchUserSearch
from app.base.outbound.adapters.postgres_account_search_index import PostgresAccountSearchIndex
from app.base.outbound.adapters.sqla_user_search import SqlaUserSearch
from app.base.outbound.search_backend import SearchBackend
from app.base.outbound.search_elasticsearch.client import make_elasticsearch_client


class SearchBackendProvider(Provider):
    scope = Scope.REQUEST

    @provide(scope=Scope.APP)
    def provide_search_backend(self, settings: SearchSettings) -> SearchBackend:
        return SearchBackend(name=settings.BACKEND)

    @provide(scope=Scope.APP)
    async def provide_elasticsearch_client(self, settings: ElasticsearchSettings) -> AsyncIterator[AsyncElasticsearch]:
        # One per process, closed when the app shuts down. Made only when a search asks for it, and
        # making it opens no connection, so a Postgres-only deployment never reaches Elasticsearch.
        client = make_elasticsearch_client(
            url=settings.URL,
            username=settings.USERNAME,
            password=settings.PASSWORD,
            request_timeout_s=settings.REQUEST_TIMEOUT_S,
        )
        yield client
        await client.close()

    @provide
    def provide_account_search_index(
        self,
        backend: SearchBackend,
        session: AsyncSession,
        client: AsyncElasticsearch,
    ) -> AccountSearchIndex:
        # On Postgres there's nothing to keep in step: its own index goes with the row (Step 11).
        if backend.is_elasticsearch:
            return ElasticsearchAccountSearchIndex(client, session)
        return PostgresAccountSearchIndex()

    # The handler base subscribes in its own lists (src/app/base/main/modules.py; Decision 19).
    sync_account_search_index = provide(SyncAccountSearchIndex)


class CliSearchBackendProvider(SearchBackendProvider):
    """
    The CLI's version of SearchBackendProvider: the same bindings, but one Elasticsearch client per
    command rather than per process (docs/plans/11-search.md, the human checks' open item 1).

    The CLI runs each command in its own event loop (`asyncio.run` in the command) and closes its
    shared resources in a second loop, after the command's has ended (main/cli/root_group.py). A
    one-per-process client opened in the first loop can't close its connection from the second, and
    aiohttp warned "Unclosed connector" on every `search reindex`. Belonging to the command's request
    scope, the client closes when the command's `async with container()` block ends, in its own loop.
    The web app and the worker each run one long-lived loop, so they keep one client per process.
    """

    @provide(scope=Scope.REQUEST)
    async def provide_elasticsearch_client(self, settings: ElasticsearchSettings) -> AsyncIterator[AsyncElasticsearch]:
        client = make_elasticsearch_client(
            url=settings.URL,
            username=settings.USERNAME,
            password=settings.PASSWORD,
            request_timeout_s=settings.REQUEST_TIMEOUT_S,
        )
        yield client
        await client.close()


class SearchReindexProvider(Provider):
    """
    The CLI's `search reindex` (docs/plans/11-search.md, Step 12; Decision 20): base's own
    accounts rebuilder, the list of every index to rebuild, and the use case.
    """

    scope = Scope.REQUEST

    def __init__(self, units: Sequence[Unit] = UNITS) -> None:
        super().__init__()
        # The same units the CLI registers, so every rebuilder asked for is one a unit's CLI
        # provider binds.
        self._units = units

    accounts_index_rebuilder = provide(ElasticsearchAccountsIndexRebuilder)
    rebuild_search_indexes = provide(RebuildSearchIndexes)

    @provide
    async def provide_search_index_rebuilders(
        self, backend: SearchBackend, container: AsyncContainer
    ) -> SearchIndexRebuilders:
        # On Postgres there's nothing to rebuild: it keeps its own indexes with the rows.
        if not backend.is_elasticsearch:
            return SearchIndexRebuilders(())
        # Base's accounts index first, then each unit's, in registration order; dishka builds each
        # from this command's container, as AccountDeletionProvider builds the participants.
        rebuilder_types = (
            ElasticsearchAccountsIndexRebuilder,
            *collect_search_index_rebuilders(unit.SEARCH_INDEX_REBUILDERS for unit in self._units),
        )
        return SearchIndexRebuilders(tuple([await container.get(rebuilder_type) for rebuilder_type in rebuilder_types]))


class SearchProvider(Provider):
    scope = Scope.REQUEST

    @provide
    def provide_user_search(
        self,
        backend: SearchBackend,
        session: AsyncSession,
        client: AsyncElasticsearch,
    ) -> UserSearch:
        # Postgres's own text search by default; Elasticsearch, the optional upgrade, when
        # SEARCH_BACKEND says so (AGENTS.md Clause 6.7).
        if backend.is_elasticsearch:
            return ElasticsearchUserSearch(client, session)
        return SqlaUserSearch(session)

    search_users = provide(SearchUsers)
