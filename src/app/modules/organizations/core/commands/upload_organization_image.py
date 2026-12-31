import hashlib
import logging
from dataclasses import dataclass
from uuid import UUID

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.file_exceptions import FileTooLargeError
from app.base.core.common.ports.file_inspector import FileInspector
from app.base.core.common.ports.file_storage import FileStorage
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.modules.organizations.core.commands.organization_image_response import (
    OrganizationImageResponse,
    organization_image_response,
)
from app.modules.organizations.core.commands.ports.organization_repository import OrganizationRepository
from app.modules.organizations.core.common.authorization.current_organization_service import CurrentOrganizationService
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_image import OrganizationImage
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.common.factories.organization_image_id_factory import create_organization_image_id

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadOrganizationImageRequest:
    organization_id: UUID
    filename: str  # the name the browser sent: cleaned, and used only to show
    content: bytes  # the image itself, byte for byte


class UploadOrganizationImage:
    """
    Adds an image to an organization's `images` field (docs/plans/12-file-storage.md, Step 8;
    FIL.D2.OM.J1.A1, FIL.D5.AT.J1.A1, FIL.D5.AT.J1.A3).

    - Needs ADMIN (403 for a MEMBER, 404 for a non-member).
    - The organization's row is locked (SELECT ... FOR UPDATE), so two uploads at once can't both
      take the last place.
    - A file over its size limit is refused before anything reads it; then the inspector decides
      it is a JPEG, PNG or WebP from its own bytes, under the pixel cap (Decision 13).
    - The organization adds it last, refusing one over STORAGE_ORGANIZATION_IMAGES_MAX (Decisions 5
      and 26), before any file is written.
    - It is kept byte for byte under a random public key in the organization's own folder
      (Decisions 8, 12 and 27): written before the change is committed, and deleted again if the
      commit fails (Decision 17).
    """

    def __init__(
        self,
        current_organization_service: CurrentOrganizationService,
        organization_repository: OrganizationRepository,
        file_storage: FileStorage,
        file_inspector: FileInspector,
        transaction_manager: TransactionManager,
        utc_timer: UtcTimer,
        max_image_bytes: int,
        max_images: int,
    ) -> None:
        self._current_organization_service = current_organization_service
        self._organization_repository = organization_repository
        self._file_storage = file_storage
        self._file_inspector = file_inspector
        self._transaction_manager = transaction_manager
        self._utc_timer = utc_timer
        self._max_image_bytes = max_image_bytes
        self._max_images = max_images

    async def execute(self, request: UploadOrganizationImageRequest) -> OrganizationImageResponse:
        organization_id = OrganizationId(request.organization_id)

        # 1. ADMIN at least; a non-member gets 404 before any lookup.
        await self._current_organization_service.require_role(organization_id, OrganizationRole.ADMIN)

        # 2. Locked until the commit. None means it was deleted after the role check: still a 404.
        organization = await self._organization_repository.get_by_id(organization_id, for_update=True)
        if organization is None:
            raise OrganizationNotFoundError

        # 3. Check the file: its size first, then its content.
        content = request.content
        if len(content) > self._max_image_bytes:
            raise FileTooLargeError
        inspected = self._file_inspector.inspect_image(content)

        stored_file = StoredFile(
            storage_key=StorageKey.new(
                StorageVisibility.PUBLIC, f"organizations/{organization.id_}/images", inspected.extension
            ),
            filename=StoredFileName.from_upload(request.filename, inspected.extension),
            content_type=inspected.content_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            width=inspected.width,
            height=inspected.height,
        )
        image = OrganizationImage(
            id_=create_organization_image_id(), stored_file=stored_file, created_at=self._utc_timer.now
        )
        # 4. Refused here when the list is full, before any file is written.
        organization.add_image(image, max_images=self._max_images)

        # 5. The file, then the commit; a failed commit takes the file with it.
        await self._file_storage.save(stored_file.storage_key, content, stored_file.content_type)
        try:
            await self._transaction_manager.commit()
        except Exception:
            # No row will point at the file, so it goes too. The key names no secret (Clause 11.2).
            logger.warning("Upload organization image: commit failed, deleting %s.", stored_file.storage_key.value)
            await self._file_storage.delete(stored_file.storage_key)
            raise

        return organization_image_response(organization, image, self._file_storage)
