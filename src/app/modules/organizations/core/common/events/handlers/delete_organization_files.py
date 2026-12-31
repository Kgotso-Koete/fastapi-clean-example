import logging
from typing import ClassVar, Literal

from app.base.core.common.ports.file_storage import FileStorage
from app.modules.organizations.core.common.events.organization_deleted import OrganizationDeletedEvent

logger = logging.getLogger(__name__)


class DeleteOrganizationFiles:
    """
    Deletes a deleted organization's files from storage (docs/plans/12-file-storage.md, Step 10;
    Decision 18; FIL.D6.SY.J1.A2): its images and its documents, by clearing the organization's own
    folder, `organizations/<organization_id>`, in both places (public and private). Base's
    DeleteAccountFiles twin. Their rows are already gone with the organization, by ON DELETE
    CASCADE.

    OrganizationDeletedEvent is raised by DeleteOrganization and when the organization goes with its
    last Owner's account (docs/plans/11-search.md, Step 11b), so both paths take the files too.
    Subscribed in Organizations' own WEB_SUBSCRIPTIONS (main/module.py).
    """

    # The deletion doesn't wait for the files; with Celery on, it reaches storage through the
    # outbox, so a crash between the commit and the files can't lose it.
    DISPATCH_MODE: ClassVar[Literal["sync", "background"]] = "background"

    def __init__(self, file_storage: FileStorage) -> None:
        self._file_storage = file_storage

    async def handle(self, event: OrganizationDeletedEvent) -> None:
        logger.info("Deleting the files of organization %s", event.organization_id)
        # The same folder the upload use cases put an organization's files under (Decision 12).
        await self._file_storage.delete_owner(f"organizations/{event.organization_id}")
