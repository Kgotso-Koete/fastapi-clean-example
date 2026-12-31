from dataclasses import dataclass
from uuid import UUID

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.entities.user_image import UserImageId
from app.base.core.common.ports.file_storage import FileStorage


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteMyImageRequest:
    image_id: UUID


class DeleteMyImage:
    """
    Deletes the logged-in user's profile picture (docs/plans/12-file-storage.md, Step 7;
    FIL.D1.US.J1.A3).

    - The user's row is locked first, as for an upload, so the two can't change the list at once.
    - The user removes the image from its own `images` field; an id it doesn't hold is "not found".
    - The change is committed first, then the file deleted (Decision 17): a crash in between leaves
      a file no row points at, never a row whose file is gone.
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        file_storage: FileStorage,
        transaction_manager: TransactionManager,
    ) -> None:
        self._current_user_service = current_user_service
        self._file_storage = file_storage
        self._transaction_manager = transaction_manager

    async def execute(self, request: DeleteMyImageRequest) -> None:
        user = await self._current_user_service.get_current_user(for_update=True)
        image = user.remove_image(UserImageId(request.image_id))
        await self._transaction_manager.commit()
        await self._file_storage.delete(image.stored_file.storage_key)
