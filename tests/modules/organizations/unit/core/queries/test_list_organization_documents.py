from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.queries.list_organization_documents import (
    ListOrganizationDocuments,
    ListOrganizationDocumentsRequest,
)
from app.modules.organizations.core.queries.ports.organization_document_reader import (
    ListOrganizationDocumentsQm,
    OrganizationDocumentQm,
)
from tests.base.unit.core.common.services.factories import create_user
from tests.modules.organizations.unit.core.commands.factories import create_current_organization_service
from tests.modules.organizations.unit.core.queries.organization_document_factories import (
    FakeOrganizationDocumentReader,
)

# Listing an organization's documents (docs/plans/12-file-storage.md, Step 9; Decision 7): every
# member may, newest first; an outsider is told the organization doesn't exist.
pytestmark = pytest.mark.story("FIL.D4.OM.J2.A2")

_AVENGERS = OrganizationId(uuid4())


def _charter() -> ListOrganizationDocumentsQm:
    return ListOrganizationDocumentsQm(
        documents=[
            OrganizationDocumentQm(
                id=uuid4(),
                filename="charter.pdf",
                content_type="application/pdf",
                size_bytes=153600,
                sha256="a" * 64,
                width=None,
                height=None,
                uploaded_by_user_id=uuid4(),
                created_at=datetime(2026, 12, 26, 9, 0, tzinfo=UTC),
            )
        ]
    )


@pytest.mark.parametrize("caller_role", [OrganizationRole.MEMBER, OrganizationRole.ADMIN, OrganizationRole.OWNER])
async def test_a_member_gets_the_organizations_documents(caller_role: OrganizationRole) -> None:
    documents = _charter()
    reader = FakeOrganizationDocumentReader(lists={_AVENGERS: documents})
    sut = ListOrganizationDocuments(
        current_organization_service=create_current_organization_service(create_user(), caller_role),
        organization_document_reader=reader,
    )

    result = await sut.execute(ListOrganizationDocumentsRequest(organization_id=_AVENGERS))

    assert result == documents
    # Only the organization asked about is read (Decision 1).
    assert reader.listed == [_AVENGERS]


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_an_outsider_is_told_the_organization_does_not_exist_and_nothing_is_read() -> None:
    reader = FakeOrganizationDocumentReader(lists={_AVENGERS: _charter()})
    sut = ListOrganizationDocuments(
        current_organization_service=create_current_organization_service(create_user(), None),
        organization_document_reader=reader,
    )

    with pytest.raises(OrganizationNotFoundError):
        await sut.execute(ListOrganizationDocumentsRequest(organization_id=_AVENGERS))

    assert reader.listed == []
