"""
SyncAccountSearchIndex (docs/plans/11-search.md, Step 11; Decisions 12, 18 and 19): whenever an
account is created, edited or deleted, it asks the account search index to bring that one account
in step with Postgres. It passes only the id: the index reads the account as it is when the
handler runs, so a later change is never undone by an older copy (Decision 12).
"""

import uuid
from datetime import UTC, datetime

import pytest

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.events.account_deleted import AccountDeletedEvent
from app.base.core.common.events.handlers.sync_account_search_index import SyncAccountSearchIndex
from app.base.core.common.events.user_profile_updated import UserProfileUpdatedEvent
from app.base.core.common.events.user_registered import UserRegisteredEvent
from app.base.core.common.ports.account_search_index import AccountSearchIndex

# Keeping the index in step (docs/plans/user-stories/11-search-user-stories.md).
pytestmark = pytest.mark.story("SCH.D4.SY.J1.A1")

_AT = datetime(2026, 6, 1, 12, 30, tzinfo=UTC)
_USER_ID = UserId(uuid.uuid4())


class _RecordingAccountSearchIndex(AccountSearchIndex):
    """Keeps the id of every account it was asked to bring in step."""

    def __init__(self) -> None:
        self.synced: list[UserId] = []

    async def sync_account(self, user_id: UserId) -> None:
        self.synced.append(user_id)


def test_dispatch_mode_is_background() -> None:
    # The request that changed the account doesn't wait for Elasticsearch, and with Celery on the
    # change reaches the index through the outbox, even after a crash.
    assert SyncAccountSearchIndex.DISPATCH_MODE == "background"


@pytest.mark.parametrize(
    "event",
    [
        pytest.param(
            UserRegisteredEvent(occurred_at=_AT, user_id=_USER_ID, username="peter-parker", email="peter@example.com"),
            id="registered",
        ),
        pytest.param(UserProfileUpdatedEvent(occurred_at=_AT, user_id=_USER_ID), id="profile_updated"),
        pytest.param(
            AccountDeletedEvent(occurred_at=_AT, user_id=_USER_ID, username="peter-parker", email="peter@example.com"),
            id="deleted",
        ),
    ],
)
async def test_brings_that_one_account_in_step(
    event: UserRegisteredEvent | UserProfileUpdatedEvent | AccountDeletedEvent,
) -> None:
    index = _RecordingAccountSearchIndex()

    await SyncAccountSearchIndex(index).handle(event)

    assert index.synced == [_USER_ID]
