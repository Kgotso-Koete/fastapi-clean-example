import hashlib
from datetime import timedelta

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.modules.organizations.core.commands.ports.organization_document_repository import (
    OrganizationDocumentRepository,
)
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_document import (
    OrganizationDocument,
    OrganizationDocumentId,
)
from app.modules.organizations.core.common.factories.organization_document_id_factory import (
    create_organization_document_id,
)
from tests.modules.organizations.unit.core.commands.factories import NOW

# Shared fakes for the unit tests of an organization's documents (docs/plans/12-file-storage.md,
# Step 9). The file storage and inspector fakes are base's
# (tests/base/unit/core/commands/user_documents/factories.py), and the organization's own repository
# and transaction fakes are the images' (organization_images/factories.py).


def make_organization_document(organization_id: OrganizationId, uploaded_by: UserId) -> OrganizationDocument:
    """A stored PDF of the organization's, as UploadOrganizationDocument would have recorded it."""
    content = b"%PDF-1.7\n a stored organization document"
    return OrganizationDocument(
        id_=create_organization_document_id(),
        organization_id=organization_id,
        uploaded_by_user_id=uploaded_by,
        stored_file=StoredFile(
            storage_key=StorageKey.new(StorageVisibility.PRIVATE, f"organizations/{organization_id}/documents", ".pdf"),
            filename=StoredFileName("charter.pdf"),
            content_type="application/pdf",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
        ),
        created_at=UtcDatetime(NOW - timedelta(days=1)),
    )


class FakeOrganizationDocumentRepository(OrganizationDocumentRepository):
    """
    Records each document added and removed, in the shared `log` too, answers a fixed count, and
    finds a document only among its own organization's, as the real query filters by organization.
    """

    def __init__(
        self,
        *,
        count: int = 0,
        documents: list[OrganizationDocument] | None = None,
        log: list[str] | None = None,
    ) -> None:
        self.added: list[OrganizationDocument] = []
        self.removed: list[OrganizationDocument] = []
        self._count = count
        self._documents = documents or []
        self._log = log if log is not None else []

    def add(self, document: OrganizationDocument) -> None:
        self._log.append("add")
        self.added.append(document)

    async def count_for_organization(self, organization_id: OrganizationId) -> int:
        return self._count

    async def get_for_organization(
        self, document_id: OrganizationDocumentId, organization_id: OrganizationId
    ) -> OrganizationDocument | None:
        return next((d for d in self._documents if d.id_ == document_id and d.organization_id == organization_id), None)

    async def remove(self, document: OrganizationDocument) -> None:
        self._log.append("remove")
        self.removed.append(document)
