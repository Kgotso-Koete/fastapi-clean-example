import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import TypedDict
from uuid import UUID

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.file_exceptions import FileCountLimitError, FileTooLargeError
from app.base.core.common.ports.file_inspector import FileInspector
from app.base.core.common.ports.file_storage import FileStorage
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.modules.organizations.core.commands.ports.organization_document_repository import (
    OrganizationDocumentRepository,
)
from app.modules.organizations.core.commands.ports.organization_repository import OrganizationRepository
from app.modules.organizations.core.common.authorization.current_organization_service import CurrentOrganizationService
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_document import OrganizationDocument
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.common.factories.organization_document_id_factory import (
    create_organization_document_id,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class UploadOrganizationDocumentRequest:
    organization_id: UUID
    filename: str  # the name the browser sent: cleaned, and used only to show and to name a download
    content: bytes  # the file itself, byte for byte


class UploadOrganizationDocumentResponse(TypedDict):
    # A user document's fields plus who uploaded it (docs/plans/12-file-storage.md, "What the API
    # returns"). Its storage key is never returned, and its download link is the route's to build
    # (Decision 9).
    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    uploaded_by_user_id: UUID | None
    created_at: datetime


class UploadOrganizationDocument:
    """
    Uploads one of an organization's documents (docs/plans/12-file-storage.md, Step 9;
    FIL.D4.OM.J2.A1, FIL.D5.AT.J1.A1, FIL.D5.AT.J1.A3).

    - Needs ADMIN, for now (403 for a MEMBER, 404 for a non-member; Decision 7).
    - The organization's row is locked (SELECT ... FOR UPDATE), so two uploads at once can't both
      take the last place under the count limit.
    - A file over its size limit is refused before anything reads it; then the inspector decides
      its type from its own bytes, never from its name (Decision 14).
    - It is stored byte for byte under a random private key in the organization's own folder
      (Decision 12), with who uploaded it, and its row records the SHA-256 fingerprint of exactly
      those bytes (Decision 8).
    - The file is written before its row, and deleted again if the commit fails (Decision 17).

    The limits arrive as plain numbers, from base's FileLimits (Decision 37).
    """

    def __init__(
        self,
        current_organization_service: CurrentOrganizationService,
        organization_repository: OrganizationRepository,
        organization_document_repository: OrganizationDocumentRepository,
        file_storage: FileStorage,
        file_inspector: FileInspector,
        transaction_manager: TransactionManager,
        utc_timer: UtcTimer,
        max_document_bytes: int,
        max_documents: int,
    ) -> None:
        self._current_organization_service = current_organization_service
        self._organization_repository = organization_repository
        self._organization_document_repository = organization_document_repository
        self._file_storage = file_storage
        self._file_inspector = file_inspector
        self._transaction_manager = transaction_manager
        self._utc_timer = utc_timer
        self._max_document_bytes = max_document_bytes
        self._max_documents = max_documents

    async def execute(self, request: UploadOrganizationDocumentRequest) -> UploadOrganizationDocumentResponse:
        organization_id = OrganizationId(request.organization_id)

        # 1. ADMIN at least; a non-member gets 404 before any lookup. The caller is the uploader.
        _, caller = await self._current_organization_service.require_role(organization_id, OrganizationRole.ADMIN)

        # 2. Locked until the commit, so the count below can't go stale. None means it was deleted
        #    after the role check: still a 404.
        organization = await self._organization_repository.get_by_id(organization_id, for_update=True)
        if organization is None:
            raise OrganizationNotFoundError

        # 3. Check the file: its size first, then its content, then whether there is room for it.
        content = request.content
        if len(content) > self._max_document_bytes:
            raise FileTooLargeError
        inspected = self._file_inspector.inspect_document(content)
        if await self._organization_document_repository.count_for_organization(organization.id_) >= self._max_documents:
            raise FileCountLimitError

        filename = StoredFileName.from_upload(request.filename, inspected.extension)
        stored_file = StoredFile(
            storage_key=StorageKey.new(
                StorageVisibility.PRIVATE, f"organizations/{organization.id_}/documents", inspected.extension
            ),
            filename=filename,
            content_type=inspected.content_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            width=inspected.width,
            height=inspected.height,
        )
        document = OrganizationDocument(
            id_=create_organization_document_id(),
            organization_id=organization.id_,
            uploaded_by_user_id=caller.id_,
            stored_file=stored_file,
            created_at=self._utc_timer.now,
        )

        # 4. The file, then its row and the commit; a failed commit takes the file with it.
        await self._file_storage.save(
            stored_file.storage_key, content, stored_file.content_type, download_name=filename
        )
        self._organization_document_repository.add(document)
        try:
            await self._transaction_manager.commit()
        except Exception:
            # No row will point at the file, so it goes too. The key names no secret (Clause 11.2).
            logger.warning("Upload organization document: commit failed, deleting %s.", stored_file.storage_key.value)
            await self._file_storage.delete(stored_file.storage_key)
            raise

        return UploadOrganizationDocumentResponse(
            id=document.id_,
            filename=filename.value,
            content_type=stored_file.content_type,
            size_bytes=stored_file.size_bytes,
            sha256=stored_file.sha256,
            width=stored_file.width,
            height=stored_file.height,
            uploaded_by_user_id=document.uploaded_by_user_id,
            created_at=document.created_at.value,
        )
