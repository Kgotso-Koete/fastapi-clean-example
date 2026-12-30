import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import TypedDict
from uuid import UUID

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.entities.user_image import UserImage
from app.base.core.common.factories.user_image_id_factory import create_user_image_id
from app.base.core.common.file_exceptions import FileTooLargeError
from app.base.core.common.ports.file_inspector import FileInspector
from app.base.core.common.ports.file_storage import FileStorage
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadMyImageRequest:
    filename: str  # the name the browser sent: cleaned, and used only to show
    content: bytes  # the image itself, byte for byte


class UploadMyImageResponse(TypedDict):
    # An image's fields (docs/plans/12-file-storage.md, "What the API returns"): never its storage
    # key, but its link, which comes from the storage port (Decision 9).
    id: UUID
    url: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    position: int
    created_at: datetime


class UploadMyImage:
    """
    Uploads the logged-in user's profile picture (docs/plans/12-file-storage.md, Step 7;
    FIL.D1.US.J1.A1, FIL.D5.AT.J1.A1, FIL.D5.AT.J1.A3).

    - The user's row is locked first (SELECT ... FOR UPDATE), so two uploads at once can't both
      take the one place.
    - A file over its size limit is refused before anything reads it; then the inspector decides
      it is a JPEG, PNG or WebP from its own bytes, under the pixel cap (Decision 13).
    - The user adds it to its own `images` field, which refuses a second one (Decision 26), before
      any file is written.
    - It is kept byte for byte under a random public key in the user's own folder (Decisions 8, 12
      and 27): written before the change is committed, and deleted again if the commit fails
      (Decision 17).
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        file_storage: FileStorage,
        file_inspector: FileInspector,
        transaction_manager: TransactionManager,
        utc_timer: UtcTimer,
        max_image_bytes: int,
    ) -> None:
        self._current_user_service = current_user_service
        self._file_storage = file_storage
        self._file_inspector = file_inspector
        self._transaction_manager = transaction_manager
        self._utc_timer = utc_timer
        self._max_image_bytes = max_image_bytes

    async def execute(self, request: UploadMyImageRequest) -> UploadMyImageResponse:
        user = await self._current_user_service.get_current_user(for_update=True)

        content = request.content
        if len(content) > self._max_image_bytes:
            raise FileTooLargeError
        inspected = self._file_inspector.inspect_image(content)

        filename = StoredFileName.from_upload(request.filename, inspected.extension)
        stored_file = StoredFile(
            storage_key=StorageKey.new(StorageVisibility.PUBLIC, f"users/{user.id_}/images", inspected.extension),
            filename=filename,
            content_type=inspected.content_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            width=inspected.width,
            height=inspected.height,
        )
        image = UserImage(id_=create_user_image_id(), stored_file=stored_file, created_at=self._utc_timer.now)
        # Refused here when the user already has a picture, before any file is written.
        user.add_image(image)

        await self._file_storage.save(stored_file.storage_key, content, stored_file.content_type)
        try:
            await self._transaction_manager.commit()
        except Exception:
            # No row will point at the file, so it goes too. The key names no secret (Clause 11.2).
            logger.warning("Upload my image: commit failed, deleting %s.", stored_file.storage_key.value)
            await self._file_storage.delete(stored_file.storage_key)
            raise

        return UploadMyImageResponse(
            id=image.id_,
            url=self._file_storage.public_url(stored_file.storage_key),
            filename=filename.value,
            content_type=stored_file.content_type,
            size_bytes=stored_file.size_bytes,
            sha256=stored_file.sha256,
            width=stored_file.width,
            height=stored_file.height,
            position=user.images.index(image),
            created_at=image.created_at.value,
        )
