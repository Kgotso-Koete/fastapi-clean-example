from dataclasses import dataclass
from uuid import UUID

from app.base.core.common.ports.file_storage import DownloadLink, FileContent, FileStorage
from app.base.core.common.value_objects.storage_key import StorageKey
from app.modules.organizations.core.common.authorization.current_organization_service import CurrentOrganizationService
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.common.organization_exceptions import OrganizationDocumentNotFoundError
from app.modules.organizations.core.queries.ports.organization_document_reader import OrganizationDocumentReader


@dataclass(frozen=True, slots=True, kw_only=True)
class DownloadOrganizationDocumentRequest:
    organization_id: UUID
    document_id: UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class DownloadOrganizationDocumentResponse:
    # The stored bytes, unchanged, with what the route needs to send them as a download (Decision
    # 14): the cleaned name a browser saves them as, and the type detected at upload. On S3 or R2, a
    # short-lived link to redirect to instead (Decision 16).
    file: FileContent | DownloadLink
    filename: str
    content_type: str


class DownloadOrganizationDocument:
    """
    Sends one of an organization's documents (docs/plans/12-file-storage.md, Step 9;
    FIL.D4.OM.J2.A2, FIL.D5.AT.J2.A1).

    - Open to every member (404 for a non-member; Decision 7), checked every time the download is
      asked for (Decision 16).
    - The document is looked up among this organization's own only, so another organization's is
      "not found", the same as an id that never existed (Decision 1). Only then are its bytes
      fetched from storage.
    """

    def __init__(
        self,
        current_organization_service: CurrentOrganizationService,
        organization_document_reader: OrganizationDocumentReader,
        file_storage: FileStorage,
    ) -> None:
        self._current_organization_service = current_organization_service
        self._organization_document_reader = organization_document_reader
        self._file_storage = file_storage

    async def execute(self, request: DownloadOrganizationDocumentRequest) -> DownloadOrganizationDocumentResponse:
        organization_id = OrganizationId(request.organization_id)
        await self._current_organization_service.require_role(organization_id, OrganizationRole.MEMBER)

        download = await self._organization_document_reader.get_download_for_organization(
            request.document_id, organization_id
        )
        if download is None:
            raise OrganizationDocumentNotFoundError

        file = await self._file_storage.private_download(StorageKey(download["storage_key"]))
        return DownloadOrganizationDocumentResponse(
            file=file,
            filename=download["filename"],
            content_type=download["content_type"],
        )
