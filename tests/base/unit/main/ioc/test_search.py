"""
Which account search the web app uses (docs/plans/11-search.md, Step 10; SCH.D4.OP.J1.A1): Postgres
by default, Elasticsearch when SEARCH_BACKEND=elasticsearch, "with one setting".

As in test_rate_limits.py, these build a container from just the provider under test, and ask it
which adapter it resolves. The database session is a stand-in, since building an adapter never uses
it, and building the Elasticsearch client never connects.
"""

from typing import cast

import pytest
from dishka import Provider, Scope, make_async_container, provide
from elasticsearch import AsyncElasticsearch
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.ports.account_search_index import AccountSearchIndex
from app.base.core.queries.ports.user_search import UserSearch
from app.base.main.cli.provider import get_cli_providers
from app.base.main.config.settings import ElasticsearchSettings, SearchSettings
from app.base.main.ioc.search import CliSearchBackendProvider, SearchBackendProvider, SearchProvider
from app.base.outbound.adapters.elasticsearch_account_search_index import ElasticsearchAccountSearchIndex
from app.base.outbound.adapters.elasticsearch_user_search import ElasticsearchUserSearch
from app.base.outbound.adapters.postgres_account_search_index import PostgresAccountSearchIndex
from app.base.outbound.adapters.sqla_user_search import SqlaUserSearch
from app.base.outbound.search_backend import SearchBackend

pytestmark = pytest.mark.story("SCH.D4.OP.J1.A1")


class _StandInSessionProvider(Provider):
    scope = Scope.REQUEST

    @provide
    def provide_session(self) -> AsyncSession:
        return cast(AsyncSession, object())


@pytest.mark.parametrize(
    ("backend", "expected"),
    [
        pytest.param("postgres", SqlaUserSearch, id="postgres"),
        pytest.param("elasticsearch", ElasticsearchUserSearch, id="elasticsearch"),
    ],
)
async def test_account_search_answers_from_the_backend_search_backend_names(
    backend: str, expected: type[UserSearch]
) -> None:
    # skip_validation: only these providers are listed, so dishka would otherwise refuse the
    # container for SearchUsers' own dependencies, which this test never asks for.
    container = make_async_container(
        SearchProvider(),
        SearchBackendProvider(),
        _StandInSessionProvider(),
        context={
            SearchSettings: SearchSettings.model_validate({"BACKEND": backend}),
            ElasticsearchSettings: ElasticsearchSettings(),
        },
        skip_validation=True,
    )
    try:
        async with container() as request_container:
            user_search = await request_container.get(UserSearch)
            search_backend = await request_container.get(SearchBackend)
    finally:
        await container.close()

    assert isinstance(user_search, expected)
    assert search_backend.name == backend


@pytest.mark.story("SCH.D4.SY.J1.A1")
@pytest.mark.parametrize(
    ("backend", "expected"),
    [
        pytest.param("postgres", PostgresAccountSearchIndex, id="postgres"),
        pytest.param("elasticsearch", ElasticsearchAccountSearchIndex, id="elasticsearch"),
    ],
)
async def test_the_account_index_is_kept_in_step_on_the_backend_search_backend_names(
    backend: str, expected: type[AccountSearchIndex]
) -> None:
    # SearchBackendProvider is what the web app, the CLI and the worker share
    # (docs/plans/11-search.md, Step 11): the account index handler runs in all three.
    container = make_async_container(
        SearchBackendProvider(),
        _StandInSessionProvider(),
        context={
            SearchSettings: SearchSettings.model_validate({"BACKEND": backend}),
            ElasticsearchSettings: ElasticsearchSettings(),
        },
    )
    try:
        async with container() as request_container:
            index = await request_container.get(AccountSearchIndex)
    finally:
        await container.close()

    assert isinstance(index, expected)


async def test_the_elasticsearch_client_is_one_per_process() -> None:
    # Like the database engine, it keeps a pool of connections, so every request shares it.
    container = make_async_container(
        SearchBackendProvider(),
        context={SearchSettings: SearchSettings(), ElasticsearchSettings: ElasticsearchSettings()},
        skip_validation=True,
    )
    try:
        async with container() as first_request:
            first = await first_request.get(AsyncElasticsearch)
        async with container() as second_request:
            second = await second_request.get(AsyncElasticsearch)
    finally:
        await container.close()

    assert first is second


async def test_the_cli_opens_a_client_for_each_command_and_closes_it_with_the_command() -> None:
    # The CLI runs each command in its own event loop and closes its shared resources in another,
    # after the command's has ended (main/cli/root_group.py), so a one-per-process client was left
    # with an open connection ("Unclosed connector", human check 10). In the CLI the client belongs to
    # the command's request scope instead, which closes inside the command's own loop
    # (docs/plans/11-search.md, the human checks' open item 1).
    container = make_async_container(
        CliSearchBackendProvider(),
        context={SearchSettings: SearchSettings(), ElasticsearchSettings: ElasticsearchSettings()},
        skip_validation=True,
    )
    try:
        async with container() as first_command:
            first = await first_command.get(AsyncElasticsearch)
        async with container() as second_command:
            second = await second_command.get(AsyncElasticsearch)
    finally:
        await container.close()

    assert first is not second


def test_the_cli_is_built_with_its_own_search_backend_provider() -> None:
    providers = get_cli_providers()

    assert any(isinstance(provider, CliSearchBackendProvider) for provider in providers)
