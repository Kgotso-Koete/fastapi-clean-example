from abc import abstractmethod
from datetime import datetime
from typing import Protocol, TypedDict
from uuid import UUID

from app.modules.organizations.core.common.entities.organization import OrganizationId


class OrganizationDocumentQm(TypedDict):
    # A user document's fields plus who uploaded it (docs/plans/12-file-storage.md, "What the API
    # returns"). Never its storage key (Decision 9). Its download link is built by the route.
    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    uploaded_by_user_id: UUID | None  # None once that account is deleted (FIL.D6.SY.J1.A1)
    created_at: datetime


class ListOrganizationDocumentsQm(TypedDict):
    # No paging: at most STORAGE_DOCUMENTS_MAX documents, 10 by default (Decision 6).
    documents: list[OrganizationDocumentQm]


class OrganizationDocumentDownloadQm(TypedDict):
    # What a download needs from the row: where the bytes are, the name a browser saves them as,
    # and the type detected at upload. Used inside the app only, never returned as it stands.
    storage_key: str
    filename: str
    content_type: str


class OrganizationDocumentReader(Protocol):
    """
    An organization's documents, for the queries that read them (docs/plans/12-file-storage.md,
    Step 9): base's UserDocumentReader twin. It checks nothing itself: who may call is the query use
    cases' business, through CurrentOrganizationService.
    """

    @abstractmethod
    async def list_by_organization(self, organization_id: OrganizationId) -> ListOrganizationDocumentsQm:
        """That organization's documents only, newest first (FIL.D4.OM.J2.A2)."""
        ...

    @abstractmethod
    async def get_download_for_organization(
        self, document_id: UUID, organization_id: OrganizationId
    ) -> OrganizationDocumentDownloadQm | None:
        """
        A document's download details, only if it is that organization's: the organization is part
        of the lookup itself, so another organization's document never comes back (FIL.D5.AT.J2.A1;
        Decision 1).
        """
        ...
