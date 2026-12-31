from abc import abstractmethod
from typing import Protocol

from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_document import (
    OrganizationDocument,
    OrganizationDocumentId,
)


class OrganizationDocumentRepository(Protocol):
    """
    An organization's documents, for the commands that change them (docs/plans/12-file-storage.md,
    Step 9): base's UserDocumentRepository twin. Transactional: commit required. Its methods are
    added as the use cases need them.
    """

    @abstractmethod
    def add(self, document: OrganizationDocument) -> None: ...

    @abstractmethod
    async def count_for_organization(self, organization_id: OrganizationId) -> int:
        """How many documents the organization holds, for the upload's limit (Decision 6)."""
        ...

    @abstractmethod
    async def get_for_organization(
        self, document_id: OrganizationDocumentId, organization_id: OrganizationId
    ) -> OrganizationDocument | None:
        """
        The document with that id, only if it is that organization's: the organization is part of
        the lookup itself, so another organization's document can never be returned
        (FIL.D5.AT.J2.A1; Decision 1).
        """
        ...

    @abstractmethod
    async def remove(self, document: OrganizationDocument) -> None: ...
