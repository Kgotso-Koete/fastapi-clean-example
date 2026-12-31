from uuid import UUID, uuid4

import pytest

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.modules.organizations.core.commands.delete_organization_document import (
    DeleteOrganizationDocument,
    DeleteOrganizationDocumentRequest,
)
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.common.organization_exceptions import OrganizationDocumentNotFoundError
from tests.base.unit.core.commands.user_documents.factories import FakeFileStorage
from tests.base.unit.core.common.services.factories import create_user
from tests.modules.organizations.unit.core.commands.factories import create_current_organization_service
from tests.modules.organizations.unit.core.commands.organization_documents.factories import (
    FakeOrganizationDocumentRepository,
    make_organization_document,
)
from tests.modules.organizations.unit.core.commands.organization_images.factories import (
    LoggingTransactionManager,
    make_organization,
)

# Deleting one of an organization's documents (docs/plans/12-file-storage.md, Step 9; Decisions 7
# and 17): an Admin or Owner only, for now; the row is removed and committed, then the file deleted.
pytestmark = pytest.mark.story("FIL.D4.OM.J2.A3")


class _Harness:
    """
    The Avengers, holding one document, and a caller with `caller_role` in it (None: not a member).
    The repository also holds one document of another organization's, the X-Men's.
    """

    def __init__(self, *, caller_role: OrganizationRole | None = OrganizationRole.ADMIN) -> None:
        self.caller = create_user()
        self.organization = make_organization(self.caller.id_)
        self.document = make_organization_document(self.organization.id_, self.caller.id_)
        self.x_men_document = make_organization_document(OrganizationId(uuid4()), self.caller.id_)
        self.log: list[str] = []
        self.storage = FakeFileStorage(self.log)
        self.storage.files[self.document.stored_file.storage_key] = b"%PDF-1.7\n the charter"
        self.documents = FakeOrganizationDocumentRepository(
            documents=[self.document, self.x_men_document], log=self.log
        )
        self.transaction_manager = LoggingTransactionManager(self.log)
        self.sut = DeleteOrganizationDocument(
            current_organization_service=create_current_organization_service(self.caller, caller_role),
            organization_document_repository=self.documents,
            file_storage=self.storage,
            transaction_manager=self.transaction_manager,
        )

    def request(self, document_id: UUID | None = None) -> DeleteOrganizationDocumentRequest:
        # The Avengers' own document unless a test names another id.
        return DeleteOrganizationDocumentRequest(
            organization_id=self.organization.id_,
            document_id=self.document.id_ if document_id is None else document_id,
        )

    def assert_nothing_changed(self) -> None:
        assert self.documents.removed == []
        assert self.storage.deleted == []
        assert self.transaction_manager.commit_call_count == 0


@pytest.mark.parametrize("caller_role", [OrganizationRole.ADMIN, OrganizationRole.OWNER])
async def test_the_row_goes_first_then_the_file(caller_role: OrganizationRole) -> None:
    # A crash in between leaves a file no row points at, never a row whose file is gone (Decision 17).
    h = _Harness(caller_role=caller_role)

    await h.sut.execute(h.request())

    assert h.documents.removed == [h.document]
    assert h.storage.deleted == [h.document.stored_file.storage_key]
    assert h.log == ["remove", "commit", "delete"]


async def test_a_member_cant_delete_a_document() -> None:
    # Only an Owner or Admin, for now (Decision 7).
    h = _Harness(caller_role=OrganizationRole.MEMBER)

    with pytest.raises(AuthorizationError):
        await h.sut.execute(h.request())

    h.assert_nothing_changed()


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_an_outsider_is_told_the_organization_does_not_exist() -> None:
    h = _Harness(caller_role=None)

    with pytest.raises(OrganizationNotFoundError):
        await h.sut.execute(h.request())

    h.assert_nothing_changed()


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_another_organizations_document_is_not_found() -> None:
    # Decision 1's cross-organization rule: the lookup includes the organization, so a document of
    # the X-Men's asked for under the Avengers looks as if it doesn't exist.
    h = _Harness()

    with pytest.raises(OrganizationDocumentNotFoundError):
        await h.sut.execute(h.request(h.x_men_document.id_))

    h.assert_nothing_changed()


async def test_an_unknown_document_is_not_found() -> None:
    h = _Harness()

    with pytest.raises(OrganizationDocumentNotFoundError):
        await h.sut.execute(h.request(uuid4()))

    h.assert_nothing_changed()
