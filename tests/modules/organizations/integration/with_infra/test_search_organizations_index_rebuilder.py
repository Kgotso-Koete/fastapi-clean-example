"""
Organizations' part in `search reindex` (docs/plans/11-search.md, Step 12; Decision 20;
SCH.D4.OP.J1.A2): ElasticsearchOrganizationsIndexRebuilder copies every organization from
Postgres into a new organizations index and moves the alias onto it, with base's rebuild_index
(whose order is tested in tests/base/integration/with_infra/outbound/search_elasticsearch/).

Elasticsearch only: it runs under `make test-docker search=elasticsearch`.
"""

import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from elasticsearch import AsyncElasticsearch
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.commands.ports.search_index_rebuilder import RebuiltIndex
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.main.config.loader import load_elasticsearch_settings
from app.base.outbound.search_elasticsearch.client import make_elasticsearch_client
from app.modules.organizations.core.common.entities.organization import Organization
from app.modules.organizations.core.common.factories.organization_id_factory import create_organization_id
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName
from app.modules.organizations.outbound.adapters.elasticsearch_organizations_index_rebuilder import (
    ElasticsearchOrganizationsIndexRebuilder,
)
from app.modules.organizations.outbound.search_elasticsearch.organizations_index import ORGANIZATIONS_INDEX
from tests.base.integration.with_infra.factories import create_user

pytestmark = [
    pytest.mark.story("SCH.D4.OP.J1.A2"),
    pytest.mark.skipif(
        os.environ.get("SEARCH_BACKEND", "postgres") != "elasticsearch",
        reason="runs only under `make test-docker search=elasticsearch`",
    ),
]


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
        yield client
    finally:
        await client.close()


async def test_copies_every_organization_and_says_how_many(
    client: AsyncElasticsearch, it_session: AsyncSession, it_user_service: UserService
) -> None:
    owner = create_user(it_user_service, raw_username="tony-stark")
    it_session.add(owner)
    await it_session.commit()
    organizations = [
        Organization(
            id_=create_organization_id(),
            name=OrganizationName(name),
            description=Description(description),
            created_by_user_id=owner.id_,
            created_at=UtcDatetime(datetime.now(UTC)),
        )
        for name, description in [("Avengers", "Earth's mightiest heroes."), ("Defenders", "Street-level heroes.")]
    ]
    it_session.add_all(organizations)
    await it_session.commit()

    rebuilt = await ElasticsearchOrganizationsIndexRebuilder(client, it_session).rebuild()

    assert rebuilt == RebuiltIndex(index=ORGANIZATIONS_INDEX.alias, documents=2)
    response = await client.search(index=ORGANIZATIONS_INDEX.alias, query={"match_all": {}})
    assert {hit["_id"] for hit in response["hits"]["hits"]} == {str(o.id_) for o in organizations}
