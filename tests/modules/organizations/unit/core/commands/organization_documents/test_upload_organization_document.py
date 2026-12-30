import hashlib

import pytest

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.file_exceptions import FileCountLimitError, FileTooLargeError
from app.base.core.common.ports.file_inspector import FileRefusedError
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.modules.organizations.core.commands.upload_organization_document import (
    UploadOrganizationDocument,
    UploadOrganizationDocumentRequest,
)
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from tests.base.unit.core.commands.api_keys.factories import FakeUtcTimer
from tests.base.unit.core.commands.user_documents.factories import PDF, FakeFileInspector, FakeFileStorage
from tests.base.unit.core.common.services.factories import create_user
from tests.modules.organizations.unit.core.commands.factories import NOW, create_current_organization_service
from tests.modules.organizations.unit.core.commands.organization_documents.factories import (
    FakeOrganizationDocumentRepository,
)
from tests.modules.organizations.unit.core.commands.organization_images.factories import (
    FakeImagesOrganizationRepository,
    LoggingTransactionManager,
    make_organization,
)

# Uploading one of an organization's documents (docs/plans/12-file-storage.md, Step 9; Decisions 7,
# 12, 14 and 17): an Admin or Owner only, for now; checked by its content, kept byte for byte under a
# random private key in the organization's own folder, with who uploaded it, and at most
# STORAGE_DOCUMENTS_MAX per organization.
pytestmark = pytest.mark.story("FIL.D4.OM.J2.A1")

_PDF_BYTES = b"%PDF-1.7\n the Avengers' charter"
_MAX_BYTES = 1024
_MAX_DOCUMENTS = 3


class _Harness:
    """
    The Avengers, already holding `existing` documents, and a caller with `caller_role` in it (None:
    not a member). `organization_exists=False` is the row deleted after the role check passed.
    """

    def __init__(
        self,
        *,
        caller_role: OrganizationRole | None = OrganizationRole.ADMIN,
        existing: int = 0,
        organization_exists: bool = True,
        refuse: bool = False,
        fail_commit: bool = False,
    ) -> None:
        self.caller = create_user()
        self.organization = make_organization(self.caller.id_)
        self.log: list[str] = []
        self.storage = FakeFileStorage(self.log)
        self.inspector = FakeFileInspector(PDF, refuse=refuse)
        self.organizations = FakeImagesOrganizationRepository(self.organization if organization_exists else None)
        self.documents = FakeOrganizationDocumentRepository(count=existing, log=self.log)
        self.transaction_manager = LoggingTransactionManager(self.log, fail=fail_commit)
        self.sut = UploadOrganizationDocument(
            current_organization_service=create_current_organization_service(self.caller, caller_role),
            organization_repository=self.organizations,
            organization_document_repository=self.documents,
            file_storage=self.storage,
            file_inspector=self.inspector,
            transaction_manager=self.transaction_manager,
            utc_timer=FakeUtcTimer(UtcDatetime(NOW)),
            max_document_bytes=_MAX_BYTES,
            max_documents=_MAX_DOCUMENTS,
        )

    def request(self, content: bytes = _PDF_BYTES) -> UploadOrganizationDocumentRequest:
        return UploadOrganizationDocumentRequest(
            organization_id=self.organization.id_, filename="Avengers charter.html", content=content
        )

    def assert_nothing_stored(self) -> None:
        assert self.storage.files == {}
        assert self.documents.added == []
        assert self.transaction_manager.commit_call_count == 0


@pytest.mark.parametrize("caller_role", [OrganizationRole.ADMIN, OrganizationRole.OWNER])
async def test_the_document_is_kept_byte_for_byte_under_a_private_key_with_who_uploaded_it(
    caller_role: OrganizationRole,
) -> None:
    h = _Harness(caller_role=caller_role)

    await h.sut.execute(h.request())

    [document] = h.documents.added
    stored = document.stored_file
    assert document.organization_id == h.organization.id_
    assert document.uploaded_by_user_id == h.caller.id_
    # Private, in the organization's own folder (Decisions 11, 12 and 27).
    assert stored.storage_key.value.startswith(f"private/organizations/{h.organization.id_}/documents/")
    # The detected type's extension replaces the one sent (Decision 12).
    assert stored.filename.value == "Avengers-charter.pdf"
    # Byte for byte, and saved to be downloaded under its cleaned name (Decisions 8 and 16).
    assert h.storage.files == {stored.storage_key: _PDF_BYTES}
    assert h.storage.download_names == {stored.storage_key: stored.filename}
    assert stored.sha256 == hashlib.sha256(_PDF_BYTES).hexdigest()
    # The file before its row, then one commit (Decision 17).
    assert h.log == ["save", "add", "commit"]


async def test_the_answer_carries_the_documents_fields_and_who_uploaded_it() -> None:
    h = _Harness()

    response = await h.sut.execute(h.request())

    [document] = h.documents.added
    assert response == {
        "id": document.id_,
        "filename": "Avengers-charter.pdf",
        "content_type": "application/pdf",
        "size_bytes": len(_PDF_BYTES),
        "sha256": hashlib.sha256(_PDF_BYTES).hexdigest(),
        "width": None,
        "height": None,
        "uploaded_by_user_id": h.caller.id_,
        "created_at": NOW,
    }


async def test_the_organizations_row_is_locked_so_two_uploads_cant_both_take_the_last_place() -> None:
    h = _Harness()

    await h.sut.execute(h.request())

    assert h.organizations.for_update_calls == [True]


async def test_one_document_over_the_limit_is_refused_and_stores_nothing() -> None:
    h = _Harness(existing=_MAX_DOCUMENTS)

    with pytest.raises(FileCountLimitError):
        await h.sut.execute(h.request())

    h.assert_nothing_stored()


async def test_a_member_cant_upload_a_document() -> None:
    # Only an Owner or Admin, for now (Decision 7).
    h = _Harness(caller_role=OrganizationRole.MEMBER)

    with pytest.raises(AuthorizationError):
        await h.sut.execute(h.request())

    h.assert_nothing_stored()


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_an_outsider_is_told_the_organization_does_not_exist() -> None:
    # 404 rather than 403, as for every organization route (ORG.D1.US.J2.A1).
    h = _Harness(caller_role=None)

    with pytest.raises(OrganizationNotFoundError):
        await h.sut.execute(h.request())

    h.assert_nothing_stored()


async def test_an_organization_gone_after_the_role_check_is_not_found() -> None:
    h = _Harness(caller_role=OrganizationRole.OWNER, organization_exists=False)

    with pytest.raises(OrganizationNotFoundError):
        await h.sut.execute(h.request())

    h.assert_nothing_stored()


async def test_a_failed_commit_deletes_the_file_it_wrote() -> None:
    h = _Harness(fail_commit=True)

    with pytest.raises(RuntimeError, match="the database went away"):
        await h.sut.execute(h.request())

    assert h.log == ["save", "add", "commit", "delete"]
    assert h.storage.files == {}


@pytest.mark.story("FIL.D5.AT.J1.A1")
async def test_a_file_that_isnt_an_allowed_document_stores_nothing() -> None:
    h = _Harness(refuse=True)

    with pytest.raises(FileRefusedError):
        await h.sut.execute(h.request(b"<html><script>alert(1)</script></html>"))

    h.assert_nothing_stored()


@pytest.mark.story("FIL.D5.AT.J1.A3")
async def test_a_document_over_the_size_limit_is_refused_before_it_is_inspected() -> None:
    h = _Harness()

    with pytest.raises(FileTooLargeError):
        await h.sut.execute(h.request(b"x" * (_MAX_BYTES + 1)))

    h.assert_nothing_stored()
    assert h.inspector.inspected == []
