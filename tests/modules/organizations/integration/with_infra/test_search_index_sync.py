"""
Keeping organization search in step, through the real app (docs/plans/11-search.md, Step 11;
Decision 18; SCH.D4.SY.J1.A1): an owner creates an organization, then renames it, and search finds
it each time with no rebuild in between.

On Elasticsearch this walks the whole chain: the routes, CreateOrganization and UpdateOrganization
raising their events, Organizations' subscription, SyncOrganizationSearchIndex and
ElasticsearchOrganizationSearchIndex writing the document, then the search route reading it. The
index starts empty, so only the handler can have put the organization there. On Postgres the same
test passes with nothing to sync.

The app is built with Celery off, so the background handler runs inline, on this test's own event
loop, straight after the commit, as in tests/base/integration/with_infra/users/
test_search_index_sync.py.
"""

from collections.abc import Sequence
from typing import Final
from uuid import UUID

import httpx2
import pytest
from dishka import Provider
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.base.main.config.settings import AppSettings, CelerySettings
from app.base.main.modules import Unit
from app.base.main.run import make_app
from tests.modules.organizations.integration.with_infra.constants import ORGANIZATIONS_ENDPOINT
from tests.modules.organizations.integration.with_infra.helpers import create_organization_as, new_account
from tests.modules.organizations.integration.with_infra.search_index import (
    make_organizations_searchable,
    refresh_organizations_index,
)

pytestmark = pytest.mark.story("SCH.D4.SY.J1.A1")

SEARCH_ENDPOINT: Final[str] = f"{ORGANIZATIONS_ENDPOINT}search/"


@pytest.fixture
def it_fastapi_app(it_di_overrides: Sequence[Provider], it_units: Sequence[Unit]) -> FastAPI:
    # Celery off: HybridEventDispatcher runs "background" handlers inline after the commit.
    return make_app(
        *it_di_overrides,
        units=it_units,
        app_settings=AppSettings(DEBUG_MODE=False),
        celery_settings=CelerySettings(ENABLED=False),
    )


def _ids(response: httpx2.Response) -> list[UUID]:
    return [UUID(organization["id"]) for organization in response.json()["organizations"]]


async def test_an_organization_is_found_once_created_and_by_its_new_name_once_renamed(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # An empty index, as after a rebuild with no organizations yet.
    await make_organizations_searchable(it_session)
    # create_organization_as names it "Avengers" and leaves its owner logged in.
    owner = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    await refresh_organizations_index()

    assert _ids(await it_client.get(SEARCH_ENDPOINT, params={"q": "ave"})) == [organization_id]

    renamed = await it_client.patch(f"{ORGANIZATIONS_ENDPOINT}{organization_id}/", json={"name": "Defenders"})
    assert renamed.status_code == 200
    await refresh_organizations_index()

    assert _ids(await it_client.get(SEARCH_ENDPOINT, params={"q": "def"})) == [organization_id]
    # The old name is gone from the index too: no word of "Defenders" or of the unchanged
    # description, "Earth's mightiest heroes.", starts with "ave".
    assert _ids(await it_client.get(SEARCH_ENDPOINT, params={"q": "ave"})) == []
