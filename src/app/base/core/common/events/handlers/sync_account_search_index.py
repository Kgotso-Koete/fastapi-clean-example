import logging
from typing import ClassVar, Literal

from app.base.core.common.events.account_deleted import AccountDeletedEvent
from app.base.core.common.events.user_profile_updated import UserProfileUpdatedEvent
from app.base.core.common.events.user_registered import UserRegisteredEvent
from app.base.core.common.ports.account_search_index import AccountSearchIndex

logger = logging.getLogger(__name__)


class SyncAccountSearchIndex:
    """
    Keeps account search in step with Postgres (docs/plans/11-search.md, Step 11; Decisions 12, 18
    and 19; SCH.D4.SY.J1.A1): whenever an account is created, edited or deleted, it asks the index
    to bring that one account in step. Only the id goes along: the index reads the account as it is
    when this runs, so a later change is never undone by an older copy.

    Subscribed in base's own lists (BASE_WEB_SUBSCRIPTIONS, BASE_CLI_SUBSCRIPTIONS in
    src/app/base/main/modules.py), since base isn't a unit.
    """

    # The request that changed the account doesn't wait for Elasticsearch; with Celery on, the
    # change reaches the index through the outbox, even after a crash.
    DISPATCH_MODE: ClassVar[Literal["sync", "background"]] = "background"

    def __init__(self, index: AccountSearchIndex) -> None:
        self._index = index

    async def handle(self, event: UserRegisteredEvent | UserProfileUpdatedEvent | AccountDeletedEvent) -> None:
        # The id only, never the username or email: personal information may be logged, but the
        # id is all a reader needs here (AGENTS.md Clause 11.2).
        logger.info("Syncing account %s into the search index", event.user_id)
        await self._index.sync_account(event.user_id)
