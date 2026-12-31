from dataclasses import dataclass
from uuid import UUID

from app.modules.organizations.core.common.authorization.current_organization_service import CurrentOrganizationService
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.queries.ports.organization_document_reader import (
    ListOrganizationDocumentsQm,
    OrganizationDocumentReader,
)


@dataclass(frozen=True, slots=True, kw_only=True)
class ListOrganizationDocumentsRequest:
    organization_id: UUID


class ListOrganizationDocuments:
    """
    Lists an organization's documents, newest first (docs/plans/12-file-storage.md, Step 9;
    FIL.D4.OM.J2.A2, FIL.D5.AT.J2.A1).

    - Open to every member (404 for a non-member, before anything is read; Decision 7).
    - Each document with a user document's fields plus who uploaded it; never its storage key.
    """

    def __init__(
        self,
        current_organization_service: CurrentOrganizationService,
        organization_document_reader: OrganizationDocumentReader,
    ) -> None:
        self._current_organization_service = current_organization_service
        self._organization_document_reader = organization_document_reader

    async def execute(self, request: ListOrganizationDocumentsRequest) -> ListOrganizationDocumentsQm:
        organization_id = OrganizationId(request.organization_id)
        await self._current_organization_service.require_role(organization_id, OrganizationRole.MEMBER)
        return await self._organization_document_reader.list_by_organization(organization_id)
