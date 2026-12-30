import logging
from typing import ClassVar, Literal

from app.base.core.common.events.account_deleted import AccountDeletedEvent
from app.base.core.common.ports.file_storage import FileStorage

logger = logging.getLogger(__name__)


class DeleteAccountFiles:
    """
    Deletes a deleted account's files from storage (docs/plans/12-file-storage.md, Step 10;
    Decision 18; FIL.D6.SY.J1.A1): its picture and its documents, by clearing the user's own folder,
    `users/<user_id>`, in both places (public and private). Their rows are already gone with the
    account, by ON DELETE CASCADE.

    Subscribed in base's own list (BASE_WEB_SUBSCRIPTIONS in src/app/base/main/modules.py), beside
    the search index's handler, since base isn't a unit. Plan 17's AccountDeletionParticipant isn't
    used: it is called only for what the user is the last Owner of, and a user's files are always
    theirs alone.
    """

    # The deletion doesn't wait for the files; with Celery on, it reaches storage through the
    # outbox, so a crash between the commit and the files can't lose it.
    DISPATCH_MODE: ClassVar[Literal["sync", "background"]] = "background"

    def __init__(self, file_storage: FileStorage) -> None:
        self._file_storage = file_storage

    async def handle(self, event: AccountDeletedEvent) -> None:
        # The id only, never the username or email (AGENTS.md Clause 11.2).
        logger.info("Deleting the files of account %s", event.user_id)
        # The same folder the upload use cases put a user's files under (Decision 12).
        await self._file_storage.delete_owner(f"users/{event.user_id}")
