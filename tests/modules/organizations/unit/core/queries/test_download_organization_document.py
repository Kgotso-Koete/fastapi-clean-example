from uuid import UUID, uuid4

import pytest

from app.base.core.common.ports.file_storage import FileContent
from app.base.core.common.value_objects.storage_key import StorageKey
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.common.organization_exceptions import OrganizationDocumentNotFoundError
from app.modules.organizations.core.queries.download_organization_document import (
    DownloadOrganizationDocument,
    DownloadOrganizationDocumentRequest,
)
from app.modules.organizations.core.queries.ports.organization_document_reader import OrganizationDocumentDownloadQm
from tests.base.unit.core.commands.user_documents.factories import FakeFileStorage
from tests.base.unit.core.common.services.factories import create_user
from tests.modules.organizations.unit.core.commands.factories import create_current_organization_service
from tests.modules.organizations.unit.core.queries.organization_document_factories import (
    FakeOrganizationDocumentReader,
)

# Downloading one of an organization's documents (docs/plans/12-file-storage.md, Step 9; Decisions
# 1, 14 and 16): any member, checked every time it's asked for, then the stored bytes, unchanged,
# with the name a browser saves them as and the type detected at upload.
pytestmark = pytest.mark.story("FIL.D4.OM.J2.A2")

_PDF_BYTES = b"%PDF-1.7\n the Avengers' charter"
_AVENGERS = OrganizationId(uuid4())
_X_MEN = OrganizationId(uuid4())


async def _stored_charter(organization_id: OrganizationId, storage: FakeFileStorage) -> OrganizationDocumentDownloadQm:
    """A PDF saved in storage under the organization's folder, and its row's download details."""
    key = StorageKey(f"private/organizations/{organization_id}/documents/Qw3Er5Ty7Ui9Op1As3Df5Gh7.pdf")
    await storage.save(key, _PDF_BYTES, "application/pdf")
    return OrganizationDocumentDownloadQm(storage_key=key.value, filename="charter.pdf", content_type="application/pdf")


def _sut(
    caller_role: OrganizationRole | None,
    downloads: dict[tuple[UUID, OrganizationId], OrganizationDocumentDownloadQm],
    storage: FakeFileStorage,
) -> DownloadOrganizationDocument:
    return DownloadOrganizationDocument(
        current_organization_service=create_current_organization_service(create_user(), caller_role),
        organization_document_reader=FakeOrganizationDocumentReader(downloads=downloads),
        file_storage=storage,
    )


async def test_a_member_gets_the_document_byte_for_byte_with_its_name_and_type() -> None:
    storage = FakeFileStorage()
    document_id = uuid4()
    sut = _sut(OrganizationRole.MEMBER, {(document_id, _AVENGERS): await _stored_charter(_AVENGERS, storage)}, storage)

    result = await sut.execute(DownloadOrganizationDocumentRequest(organization_id=_AVENGERS, document_id=document_id))

    assert result.file == FileContent(content=_PDF_BYTES)
    assert (result.filename, result.content_type) == ("charter.pdf", "application/pdf")


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_another_organizations_document_looks_as_if_it_doesnt_exist() -> None:
    # A member of both asks for an X-Men document under the Avengers: the reader looks only among
    # the Avengers' own, so it is not found (Decision 1).
    storage = FakeFileStorage()
    document_id = uuid4()
    sut = _sut(OrganizationRole.MEMBER, {(document_id, _X_MEN): await _stored_charter(_X_MEN, storage)}, storage)

    with pytest.raises(OrganizationDocumentNotFoundError):
        await sut.execute(DownloadOrganizationDocumentRequest(organization_id=_AVENGERS, document_id=document_id))


async def test_an_unknown_document_is_not_found() -> None:
    sut = _sut(OrganizationRole.MEMBER, {}, FakeFileStorage())

    with pytest.raises(OrganizationDocumentNotFoundError):
        await sut.execute(DownloadOrganizationDocumentRequest(organization_id=_AVENGERS, document_id=uuid4()))


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_an_outsider_is_told_the_organization_does_not_exist() -> None:
    storage = FakeFileStorage()
    document_id = uuid4()
    sut = _sut(None, {(document_id, _AVENGERS): await _stored_charter(_AVENGERS, storage)}, storage)

    with pytest.raises(OrganizationNotFoundError):
        await sut.execute(DownloadOrganizationDocumentRequest(organization_id=_AVENGERS, document_id=document_id))
