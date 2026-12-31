from uuid import UUID

from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.queries.ports.organization_document_reader import (
    ListOrganizationDocumentsQm,
    OrganizationDocumentDownloadQm,
    OrganizationDocumentReader,
)

# The shared fake for the queries over an organization's documents (docs/plans/12-file-storage.md,
# Step 9): listing and downloading.


class FakeOrganizationDocumentReader(OrganizationDocumentReader):
    """
    Answers each organization's list, and finds a document's download details only under its own
    organization, as the real queries do. Records which organizations' lists were asked for.
    """

    def __init__(
        self,
        *,
        lists: dict[OrganizationId, ListOrganizationDocumentsQm] | None = None,
        downloads: dict[tuple[UUID, OrganizationId], OrganizationDocumentDownloadQm] | None = None,
    ) -> None:
        self._lists = lists or {}
        self._downloads = downloads or {}
        self.listed: list[OrganizationId] = []

    async def list_by_organization(self, organization_id: OrganizationId) -> ListOrganizationDocumentsQm:
        self.listed.append(organization_id)
        return self._lists.get(organization_id, ListOrganizationDocumentsQm(documents=[]))

    async def get_download_for_organization(
        self, document_id: UUID, organization_id: OrganizationId
    ) -> OrganizationDocumentDownloadQm | None:
        return self._downloads.get((document_id, organization_id))
