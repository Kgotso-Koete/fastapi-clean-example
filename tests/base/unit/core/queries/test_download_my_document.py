from uuid import UUID, uuid4

import pytest

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.file_exceptions import UserDocumentNotFoundError
from app.base.core.common.ports.file_storage import FileContent
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.queries.download_my_document import DownloadMyDocument, DownloadMyDocumentRequest
from app.base.core.queries.ports.user_document_reader import (
    ListUserDocumentsQm,
    UserDocumentDownloadQm,
    UserDocumentReader,
)
from tests.base.unit.core.commands.user_documents.factories import FakeFileStorage
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_user

# Downloading one of my own documents (docs/plans/12-file-storage.md, Step 6; Decisions 14 and 16):
# checked against the logged-in user every time, then the stored bytes, unchanged, with the name a
# browser saves them as and the type detected at upload.
pytestmark = pytest.mark.story("FIL.D3.US.J2.A3")

_PDF_BYTES = b"%PDF-1.7\n natasha's signed contract"


class _FakeUserDocumentReader(UserDocumentReader):
    """Finds a document's download details only for its own owner, as the real query does."""

    def __init__(self, downloads: dict[tuple[UUID, UserId], UserDocumentDownloadQm]) -> None:
        self._downloads = downloads

    async def list_by_user(self, user_id: UserId) -> ListUserDocumentsQm:
        raise NotImplementedError

    async def get_download_for_user(self, document_id: UUID, user_id: UserId) -> UserDocumentDownloadQm | None:
        return self._downloads.get((document_id, user_id))


async def _stored_contract(owner_id: UserId, storage: FakeFileStorage) -> tuple[UUID, UserDocumentDownloadQm]:
    """A PDF saved in storage, and its row's download details."""
    key = StorageKey(f"private/users/{owner_id}/documents/Mw4Tq9Zc1RbXk7Ls2Hd8Vn0e.pdf")
    await storage.save(key, _PDF_BYTES, "application/pdf")
    return uuid4(), UserDocumentDownloadQm(
        storage_key=key.value, filename="employment-contract.pdf", content_type="application/pdf"
    )


async def test_my_document_comes_back_byte_for_byte_with_its_name_and_type() -> None:
    user = create_user()
    storage = FakeFileStorage()
    document_id, download = await _stored_contract(user.id_, storage)
    sut = DownloadMyDocument(
        current_user_service=create_current_user_service(user),
        user_document_reader=_FakeUserDocumentReader({(document_id, user.id_): download}),
        file_storage=storage,
    )

    result = await sut.execute(DownloadMyDocumentRequest(document_id=document_id))

    assert result.file == FileContent(content=_PDF_BYTES)
    assert result.filename == "employment-contract.pdf"
    assert result.content_type == "application/pdf"


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_someone_elses_document_looks_as_if_it_doesnt_exist() -> None:
    # The document exists, but the reader looks only among the asker's own: not found, never a
    # "forbidden" that would tell the asker it's there.
    owner = create_user()
    someone_else = create_user()
    storage = FakeFileStorage()
    document_id, download = await _stored_contract(owner.id_, storage)
    sut = DownloadMyDocument(
        current_user_service=create_current_user_service(someone_else),
        user_document_reader=_FakeUserDocumentReader({(document_id, owner.id_): download}),
        file_storage=storage,
    )

    with pytest.raises(UserDocumentNotFoundError):
        await sut.execute(DownloadMyDocumentRequest(document_id=document_id))


async def test_an_unknown_document_is_not_found() -> None:
    user = create_user()
    sut = DownloadMyDocument(
        current_user_service=create_current_user_service(user),
        user_document_reader=_FakeUserDocumentReader({}),
        file_storage=FakeFileStorage(),
    )

    with pytest.raises(UserDocumentNotFoundError):
        await sut.execute(DownloadMyDocumentRequest(document_id=uuid4()))
