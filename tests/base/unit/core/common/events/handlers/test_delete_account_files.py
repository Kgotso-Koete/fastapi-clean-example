"""
DeleteAccountFiles (docs/plans/12-file-storage.md, Step 10; Decision 18): when a user deletes their
account, it deletes every file of theirs from storage, their picture and their documents, by
clearing their own folder in both places. The rows are already gone by ON DELETE CASCADE.
"""

import uuid
from datetime import UTC, datetime

import pytest

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.events.account_deleted import AccountDeletedEvent
from app.base.core.common.events.handlers.delete_account_files import DeleteAccountFiles
from tests.base.unit.core.commands.user_documents.factories import FakeFileStorage

# Files leave with their owner (docs/plans/user-stories/12-file-storage-user-stories.md).
pytestmark = pytest.mark.story("FIL.D6.SY.J1.A1")

_AT = datetime(2026, 12, 26, 12, 0, tzinfo=UTC)


def test_dispatch_mode_is_background() -> None:
    # The deletion doesn't wait for the files, and with Celery on it reaches storage through the
    # outbox, so a crash can't lose it (Decision 18).
    assert DeleteAccountFiles.DISPATCH_MODE == "background"


async def test_clears_that_users_own_folder_and_nothing_else() -> None:
    user_id = UserId(uuid.uuid4())
    storage = FakeFileStorage()
    event = AccountDeletedEvent(occurred_at=_AT, user_id=user_id, username="wade-wilson", email="wade@example.com")

    await DeleteAccountFiles(storage).handle(event)

    # The owner's folder, which delete_owner clears under both public/ and private/ (Decisions 12
    # and 27): `users/<user_id>`, exactly as the upload use cases build their keys.
    assert storage.deleted_owners == [f"users/{user_id}"]
    assert storage.deleted == []
