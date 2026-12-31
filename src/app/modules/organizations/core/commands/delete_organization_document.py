from dataclasses import dataclass
from uuid import UUID

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.common.ports.file_storage import FileStorage
from app.modules.organizations.core.commands.ports.organization_document_repository import (
    OrganizationDocumentRepository,
)
from app.modules.organizations.core.common.authorization.current_organization_service import CurrentOrganizationService
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_document import OrganizationDocumentId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.common.organization_exceptions import OrganizationDocumentNotFoundError


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteOrganizationDocumentRequest:
    organization_id: UUID
    document_id: UUID


class DeleteOrganizationDocument:
    """
    Deletes one of an organization's documents (docs/plans/12-file-storage.md, Step 9;
    FIL.D4.OM.J2.A3, FIL.D5.AT.J2.A1).

    - Needs ADMIN, for now (403 for a MEMBER, 404 for a non-member; Decision 7).
    - The document is looked up among this organization's own only, so another organization's is
      "not found", the same as an id that never existed.
    - Its row is removed and committed first, then its file deleted (Decision 17): a crash in
      between leaves a file no row points at, never a row whose file is gone.
    """

    def __init__(
        self,
        current_organization_service: CurrentOrganizationService,
        organization_document_repository: OrganizationDocumentRepository,
        file_storage: FileStorage,
        transaction_manager: TransactionManager,
    ) -> None:
        self._current_organization_service = current_organization_service
        self._organization_document_repository = organization_document_repository
        self._file_storage = file_storage
        self._transaction_manager = transaction_manager

    async def execute(self, request: DeleteOrganizationDocumentRequest) -> None:
        organization_id = OrganizationId(request.organization_id)

        # ADMIN at least; a non-member gets 404 before any lookup.
        await self._current_organization_service.require_role(organization_id, OrganizationRole.ADMIN)

        document = await self._organization_document_repository.get_for_organization(
            OrganizationDocumentId(request.document_id), organization_id
        )
        if document is None:
            raise OrganizationDocumentNotFoundError

        await self._organization_document_repository.remove(document)
        await self._transaction_manager.commit()
        await self._file_storage.delete(document.stored_file.storage_key)
