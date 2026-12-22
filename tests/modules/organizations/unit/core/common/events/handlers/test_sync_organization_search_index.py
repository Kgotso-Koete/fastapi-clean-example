"""
SyncOrganizationSearchIndex (docs/plans/11-search.md, Step 11; Decisions 12 and 18): whenever an
organization is created, updated or deleted, it asks the organization search index to bring that
one organization in step with Postgres. Only the id goes along: the index reads the organization as
it is when the handler runs (Decision 12).
"""

import uuid
from datetime import UTC, datetime

import pytest

from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.events.handlers.sync_organization_search_index import (
    SyncOrganizationSearchIndex,
)
from app.modules.organizations.core.common.events.organization_created import OrganizationCreatedEvent
from app.modules.organizations.core.common.events.organization_deleted import OrganizationDeletedEvent
from app.modules.organizations.core.common.events.organization_updated import OrganizationUpdatedEvent
from app.modules.organizations.core.common.ports.organization_search_index import OrganizationSearchIndex

# Keeping the index in step (docs/plans/user-stories/11-search-user-stories.md).
pytestmark = pytest.mark.story("SCH.D4.SY.J1.A1")

_AT = datetime(2026, 6, 1, 12, 30, tzinfo=UTC)
_ORGANIZATION_ID = OrganizationId(uuid.uuid4())


class _RecordingOrganizationSearchIndex(OrganizationSearchIndex):
    """Keeps the id of every organization it was asked to bring in step."""

    def __init__(self) -> None:
        self.synced: list[OrganizationId] = []

    async def sync_organization(self, organization_id: OrganizationId) -> None:
        self.synced.append(organization_id)


def test_dispatch_mode_is_background() -> None:
    # The request that changed the organization doesn't wait for Elasticsearch.
    assert SyncOrganizationSearchIndex.DISPATCH_MODE == "background"


@pytest.mark.parametrize(
    "event",
    [
        pytest.param(OrganizationCreatedEvent(occurred_at=_AT, organization_id=_ORGANIZATION_ID), id="created"),
        pytest.param(OrganizationUpdatedEvent(occurred_at=_AT, organization_id=_ORGANIZATION_ID), id="updated"),
        pytest.param(OrganizationDeletedEvent(occurred_at=_AT, organization_id=_ORGANIZATION_ID), id="deleted"),
    ],
)
async def test_brings_that_one_organization_in_step(
    event: OrganizationCreatedEvent | OrganizationUpdatedEvent | OrganizationDeletedEvent,
) -> None:
    index = _RecordingOrganizationSearchIndex()

    await SyncOrganizationSearchIndex(index).handle(event)

    assert index.synced == [_ORGANIZATION_ID]
