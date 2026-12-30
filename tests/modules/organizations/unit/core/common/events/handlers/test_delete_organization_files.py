"""
DeleteOrganizationFiles (docs/plans/12-file-storage.md, Step 10; Decision 18): when an organization
is deleted, by DeleteOrganization or with its last Owner's account, it deletes every file of the
organization's from storage, its images and its documents, by clearing the organization's own folder
in both places. The rows are already gone by ON DELETE CASCADE.
"""

import uuid
from datetime import UTC, datetime

import pytest

from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.events.handlers.delete_organization_files import DeleteOrganizationFiles
from app.modules.organizations.core.common.events.organization_deleted import OrganizationDeletedEvent
from tests.base.unit.core.commands.user_documents.factories import FakeFileStorage

# Files leave with their owner (docs/plans/user-stories/12-file-storage-user-stories.md).
pytestmark = pytest.mark.story("FIL.D6.SY.J1.A2")

_AT = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)


def test_dispatch_mode_is_background() -> None:
    # The deletion doesn't wait for the files, and with Celery on it reaches storage through the
    # outbox, so a crash can't lose it (Decision 18).
    assert DeleteOrganizationFiles.DISPATCH_MODE == "background"


async def test_clears_that_organizations_own_folder_and_nothing_else() -> None:
    organization_id = OrganizationId(uuid.uuid4())
    storage = FakeFileStorage()

    await DeleteOrganizationFiles(storage).handle(
        OrganizationDeletedEvent(occurred_at=_AT, organization_id=organization_id)
    )

    # `organizations/<organization_id>`, cleared under both public/ and private/ (Decisions 12 and
    # 27), exactly as the upload use cases build their keys.
    assert storage.deleted_owners == [f"organizations/{organization_id}"]
    assert storage.deleted == []
