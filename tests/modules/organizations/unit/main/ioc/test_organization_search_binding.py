"""
Which organization search the web app uses (docs/plans/11-search.md, Step 10; SCH.D4.OP.J1.A1):
the one base's SearchBackend names, so the one SEARCH_BACKEND setting switches both searches.

The organizations module may not import base's settings (the unit-order import rule), so it reads
the choice from base's SearchBackend, and the shared Elasticsearch client from the container. Here
both are stand-ins, as is the database session: building an adapter uses none of them.
"""

from typing import Literal, cast

import pytest
from dishka import Provider, Scope, make_async_container, provide
from elasticsearch import AsyncElasticsearch
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.outbound.search_backend import SearchBackend
from app.modules.organizations.core.common.ports.organization_search_index import OrganizationSearchIndex
from app.modules.organizations.core.queries.ports.organization_search import OrganizationSearch
from app.modules.organizations.main.ioc.providers import OrganizationsWebProvider, OrganizationsWorkerProvider
from app.modules.organizations.outbound.adapters.elasticsearch_organization_search import (
    ElasticsearchOrganizationSearch,
)
from app.modules.organizations.outbound.adapters.elasticsearch_organization_search_index import (
    ElasticsearchOrganizationSearchIndex,
)
from app.modules.organizations.outbound.adapters.postgres_organization_search_index import (
    PostgresOrganizationSearchIndex,
)
from app.modules.organizations.outbound.adapters.sqla_organization_search import SqlaOrganizationSearch

pytestmark = pytest.mark.story("SCH.D4.OP.J1.A1")


def _stand_ins(backend: Literal["postgres", "elasticsearch"]) -> Provider:
    class StandIns(Provider):
        scope = Scope.REQUEST

        @provide(scope=Scope.APP)
        def provide_search_backend(self) -> SearchBackend:
            return SearchBackend(name=backend)

        @provide(scope=Scope.APP)
        def provide_client(self) -> AsyncElasticsearch:
            return cast(AsyncElasticsearch, object())

        @provide
        def provide_session(self) -> AsyncSession:
            return cast(AsyncSession, object())

    return StandIns()


@pytest.mark.parametrize(
    ("backend", "expected"),
    [
        pytest.param("postgres", SqlaOrganizationSearch, id="postgres"),
        pytest.param("elasticsearch", ElasticsearchOrganizationSearch, id="elasticsearch"),
    ],
)
async def test_organization_search_answers_from_the_backend_search_backend_names(
    backend: Literal["postgres", "elasticsearch"], expected: type[OrganizationSearch]
) -> None:
    # skip_validation: only this module's web provider is listed, so dishka would otherwise refuse
    # the container for its other bindings' dependencies, which this test never asks for.
    container = make_async_container(OrganizationsWebProvider(), _stand_ins(backend), skip_validation=True)
    try:
        async with container() as request_container:
            organization_search = await request_container.get(OrganizationSearch)
    finally:
        await container.close()

    assert isinstance(organization_search, expected)


@pytest.mark.story("SCH.D4.SY.J1.A1")
@pytest.mark.parametrize("provider", [OrganizationsWebProvider, OrganizationsWorkerProvider])
@pytest.mark.parametrize(
    ("backend", "expected"),
    [
        pytest.param("postgres", PostgresOrganizationSearchIndex, id="postgres"),
        pytest.param("elasticsearch", ElasticsearchOrganizationSearchIndex, id="elasticsearch"),
    ],
)
async def test_the_organization_index_is_kept_in_step_on_the_backend_search_backend_names(
    provider: type[Provider],
    backend: Literal["postgres", "elasticsearch"],
    expected: type[OrganizationSearchIndex],
) -> None:
    # The index handler runs in the web app (Celery off) and in the worker (Celery on), so both
    # providers choose the same way (docs/plans/11-search.md, Step 11).
    container = make_async_container(provider(), _stand_ins(backend), skip_validation=True)
    try:
        async with container() as request_container:
            index = await request_container.get(OrganizationSearchIndex)
    finally:
        await container.close()

    assert isinstance(index, expected)
