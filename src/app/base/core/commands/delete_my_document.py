from dataclasses import dataclass
from uuid import UUID

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.user_document_repository import UserDocumentRepository
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.entities.user_document import UserDocumentId
from app.base.core.common.file_exceptions import UserDocumentNotFoundError
from app.base.core.common.ports.file_storage import FileStorage


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteMyDocumentRequest:
    document_id: UUID


class DeleteMyDocument:
    """
    Deletes one of the logged-in user's own documents (docs/plans/12-file-storage.md, Step 6;
    FIL.D3.US.J2.A4, FIL.D5.AT.J2.A1).

    - The document is looked up among the user's own only, so someone else's is "not found", the
      same as an id that never existed.
    - Its row is removed and committed first, then its file deleted (Decision 17): a crash in
      between leaves a file no row points at, never a row whose file is gone.
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        user_document_repository: UserDocumentRepository,
        file_storage: FileStorage,
        transaction_manager: TransactionManager,
    ) -> None:
        self._current_user_service = current_user_service
        self._user_document_repository = user_document_repository
        self._file_storage = file_storage
        self._transaction_manager = transaction_manager

    async def execute(self, request: DeleteMyDocumentRequest) -> None:
        user = await self._current_user_service.get_current_user()
        document = await self._user_document_repository.get_for_user(UserDocumentId(request.document_id), user.id_)
        if document is None:
            raise UserDocumentNotFoundError

        await self._user_document_repository.remove(document)
        await self._transaction_manager.commit()
        await self._file_storage.delete(document.stored_file.storage_key)
