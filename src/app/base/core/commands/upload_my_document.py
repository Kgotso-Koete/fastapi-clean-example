import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import TypedDict
from uuid import UUID

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.user_document_repository import UserDocumentRepository
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.entities.user_document import UserDocument
from app.base.core.common.factories.user_document_id_factory import create_user_document_id
from app.base.core.common.file_exceptions import FileCountLimitError, FileTooLargeError
from app.base.core.common.ports.file_inspector import FileInspector
from app.base.core.common.ports.file_storage import FileStorage
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadMyDocumentRequest:
    filename: str  # the name the browser sent: cleaned, and used only to show and to name a download
    content: bytes  # the file itself, byte for byte


class UploadMyDocumentResponse(TypedDict):
    # A document's fields (docs/plans/12-file-storage.md, "The fields each file has"). Its storage
    # key is never returned, and its download link is the route's to build (Decision 9).
    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    created_at: datetime


class UploadMyDocument:
    """
    Uploads one of the logged-in user's private documents (docs/plans/12-file-storage.md, Step 6;
    FIL.D3.US.J2.A1, FIL.D5.AT.J1.A1, FIL.D5.AT.J1.A3).

    - The user's row is locked first (SELECT ... FOR UPDATE), so two uploads at once can't both
      take the last place under the count limit.
    - A file over its size limit is refused before anything reads it; then the inspector decides
      its type from its own bytes, never from its name (Decision 14).
    - It is stored byte for byte under a random private key in the user's own folder (Decision 12),
      and its row records the SHA-256 fingerprint of exactly those bytes (Decision 8).
    - The file is written before its row, and deleted again if the commit fails (Decision 17).

    The limits arrive as plain numbers, so core never reads shared's settings.
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        file_storage: FileStorage,
        file_inspector: FileInspector,
        user_document_repository: UserDocumentRepository,
        transaction_manager: TransactionManager,
        utc_timer: UtcTimer,
        max_document_bytes: int,
        max_documents: int,
    ) -> None:
        self._current_user_service = current_user_service
        self._file_storage = file_storage
        self._file_inspector = file_inspector
        self._user_document_repository = user_document_repository
        self._transaction_manager = transaction_manager
        self._utc_timer = utc_timer
        self._max_document_bytes = max_document_bytes
        self._max_documents = max_documents

    async def execute(self, request: UploadMyDocumentRequest) -> UploadMyDocumentResponse:
        user = await self._current_user_service.get_current_user(for_update=True)

        content = request.content
        if len(content) > self._max_document_bytes:
            raise FileTooLargeError
        inspected = self._file_inspector.inspect_document(content)
        if await self._user_document_repository.count_for_user(user.id_) >= self._max_documents:
            raise FileCountLimitError

        filename = StoredFileName.from_upload(request.filename, inspected.extension)
        stored_file = StoredFile(
            storage_key=StorageKey.new(StorageVisibility.PRIVATE, f"users/{user.id_}/documents", inspected.extension),
            filename=filename,
            content_type=inspected.content_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            width=inspected.width,
            height=inspected.height,
        )
        document = UserDocument(
            id_=create_user_document_id(),
            user_id=user.id_,
            stored_file=stored_file,
            created_at=self._utc_timer.now,
        )

        await self._file_storage.save(
            stored_file.storage_key, content, stored_file.content_type, download_name=filename
        )
        self._user_document_repository.add(document)
        try:
            await self._transaction_manager.commit()
        except Exception:
            # No row will point at the file, so it goes too. The key names no secret (Clause 11.2).
            logger.warning("Upload my document: commit failed, deleting %s.", stored_file.storage_key.value)
            await self._file_storage.delete(stored_file.storage_key)
            raise

        return UploadMyDocumentResponse(
            id=document.id_,
            filename=filename.value,
            content_type=stored_file.content_type,
            size_bytes=stored_file.size_bytes,
            sha256=stored_file.sha256,
            width=stored_file.width,
            height=stored_file.height,
            created_at=document.created_at.value,
        )
