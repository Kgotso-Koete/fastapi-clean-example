"""
Keeping account search in step, through the real app (docs/plans/11-search.md, Step 11; Decisions
18 and 19; SCH.D4.SY.J1.A1): an admin renames an account, and search finds it by its new name with
no rebuild in between.

On Elasticsearch this walks the whole chain: the route, UpdateUserProfile raising
UserProfileUpdatedEvent, base's own subscription, SyncAccountSearchIndex and
ElasticsearchAccountSearchIndex writing the document, then the search route reading it. On Postgres
the same test passes with nothing to sync, as it should.

The app is built with Celery off, so the background handler runs inline, on this test's own event
loop, straight after the commit: the path a deployment without Celery takes. With Celery on, the
same handler runs from the outbox (its rows are checked by the outbox tests, and the event's
round trip through JSON by test_domain_event.py).
"""

from collections.abc import Sequence
from typing import Final

import httpx2
import pytest
from dishka import Provider
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.user import User
from app.base.core.common.services.user import UserService
from app.base.main.config.settings import AppSettings, CelerySettings
from app.base.main.modules import Unit
from app.base.main.run import make_app
from tests.base.integration.with_infra.factories import create_user
from tests.base.integration.with_infra.search_index import make_accounts_searchable, refresh_accounts_index
from tests.base.integration.with_infra.users.constants import USERS_ENDPOINT

pytestmark = pytest.mark.story("SCH.D4.SY.J1.A1")

SEARCH_ENDPOINT: Final[str] = f"{USERS_ENDPOINT}search/"


@pytest.fixture
def it_fastapi_app(it_di_overrides: Sequence[Provider], it_units: Sequence[Unit]) -> FastAPI:
    # Celery off: HybridEventDispatcher runs "background" handlers inline after the commit.
    return make_app(
        *it_di_overrides,
        units=it_units,
        app_settings=AppSettings(DEBUG_MODE=False),
        celery_settings=CelerySettings(ENABLED=False),
    )


async def test_an_account_an_admin_renames_is_found_by_its_new_name_without_a_rebuild(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_admin: User,
    it_user_service: UserService,
) -> None:
    peter = create_user(it_user_service, raw_username="peter-parker", raw_email="peter.parker@dailybugle.com")
    it_session.add(peter)
    await it_session.commit()
    # The index as a rebuild leaves it, before the rename.
    await make_accounts_searchable(it_session)

    renamed = await it_client.patch(
        f"{USERS_ENDPOINT}{peter.id_}/profile/",
        json={"username": "spider-man", "email": "spidey@example.com"},
    )
    assert renamed.status_code == 200
    # What the handler wrote, searchable now rather than within the second Elasticsearch takes.
    await refresh_accounts_index()

    found = await it_client.get(SEARCH_ENDPOINT, params={"q": "spider"})
    gone = await it_client.get(SEARCH_ENDPOINT, params={"q": "peter"})

    assert [user["username"] for user in found.json()["users"]] == ["spider-man"]
    assert gone.json()["users"] == []
