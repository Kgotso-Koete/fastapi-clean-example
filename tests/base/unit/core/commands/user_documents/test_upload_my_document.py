import hashlib
from datetime import UTC, datetime

import pytest

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.upload_my_document import UploadMyDocument, UploadMyDocumentRequest
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.entities.user import User
from app.base.core.common.file_exceptions import FileCountLimitError, FileTooLargeError
from app.base.core.common.ports.file_inspector import FileRefusedError, InspectedFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager, FakeUtcTimer
from tests.base.unit.core.commands.user_documents.factories import (
    FakeFileInspector,
    FakeFileStorage,
    FakeUserDocumentRepository,
)
from tests.base.unit.core.common.authorization.factories import FakeAccessRevoker, FakeIdentityProvider
from tests.base.unit.core.common.services.factories import create_user

# Uploading one of my own private documents (docs/plans/12-file-storage.md, Step 6; Decisions 12,
# 14 and 17): checked by its content, stored byte for byte under a random private key, and
# recorded with the seven facts every stored file has (Decision 25).
pytestmark = pytest.mark.story("FIL.D3.US.J2.A1")

_NOW = UtcDatetime(datetime(2026, 12, 24, 10, 15, tzinfo=UTC))
_PDF_BYTES = b"%PDF-1.7\n a stand-in for natasha's signed contract"
_MAX_BYTES = 1024
_MAX_DOCUMENTS = 10


class _RecordingAuthzUserFinder:
    """Returns the given user, and records whether it was asked to lock the row."""

    def __init__(self, user: User) -> None:
        self._user = user
        self.for_update_calls: list[bool] = []

    async def get_by_id(self, user_id: UserId, *, for_update: bool = False) -> User | None:
        self.for_update_calls.append(for_update)
        return self._user


class _FailingTransactionManager(TransactionManager):
    """A commit that fails, as when the database goes away mid-request."""

    def __init__(self, log: list[str]) -> None:
        self._log = log

    async def commit(self) -> None:
        self._log.append("commit")
        raise RuntimeError("the database went away")


def _make_sut(
    user: User,
    *,
    file_storage: FakeFileStorage | None = None,
    file_inspector: FakeFileInspector | None = None,
    repository: FakeUserDocumentRepository | None = None,
    transaction_manager: TransactionManager | None = None,
    user_finder: _RecordingAuthzUserFinder | None = None,
) -> UploadMyDocument:
    return UploadMyDocument(
        current_user_service=CurrentUserService(
            identity_provider=FakeIdentityProvider(user.id_),
            authz_user_finder=user_finder or _RecordingAuthzUserFinder(user),
            access_revoker=FakeAccessRevoker(),
        ),
        file_storage=file_storage or FakeFileStorage(),
        file_inspector=file_inspector or FakeFileInspector(),
        user_document_repository=repository or FakeUserDocumentRepository(),
        transaction_manager=transaction_manager or FakeTransactionManager(),
        utc_timer=FakeUtcTimer(_NOW),
        max_document_bytes=_MAX_BYTES,
        max_documents=_MAX_DOCUMENTS,
    )


async def test_the_document_is_stored_byte_for_byte_under_a_private_key_in_my_folder() -> None:
    user = create_user()
    storage = FakeFileStorage()
    repository = FakeUserDocumentRepository()
    sut = _make_sut(user, file_storage=storage, repository=repository)

    await sut.execute(UploadMyDocumentRequest(filename="Employment Contract.pdf", content=_PDF_BYTES))

    [document] = repository.added
    assert document.user_id == user.id_
    assert document.created_at == _NOW
    stored = document.stored_file
    assert stored.storage_key.value.startswith(f"private/users/{user.id_}/documents/")
    assert stored.storage_key.value.endswith(".pdf")
    assert storage.files == {stored.storage_key: _PDF_BYTES}
    # The cleaned name the uploader sent: shown in lists, and the name a download is saved as.
    assert stored.filename == StoredFileName("Employment-Contract.pdf")
    assert storage.download_names[stored.storage_key] == stored.filename
    assert stored.content_type == "application/pdf"
    assert stored.size_bytes == len(_PDF_BYTES)
    # The fingerprint of the bytes stored, the proof nothing was changed (Decision 8).
    assert stored.sha256 == hashlib.sha256(_PDF_BYTES).hexdigest()
    assert (stored.width, stored.height) == (None, None)


async def test_an_image_document_keeps_its_width_and_height() -> None:
    user = create_user()
    repository = FakeUserDocumentRepository()
    png = InspectedFile(content_type="image/png", extension=".png", width=1200, height=800)
    sut = _make_sut(user, file_inspector=FakeFileInspector(png), repository=repository)

    await sut.execute(UploadMyDocumentRequest(filename="scan", content=b"png bytes"))

    stored = repository.added[0].stored_file
    assert (stored.width, stored.height) == (1200, 800)
    assert stored.filename == StoredFileName("scan.png")


async def test_the_answer_carries_the_documents_fields() -> None:
    user = create_user()
    repository = FakeUserDocumentRepository()
    sut = _make_sut(user, repository=repository)

    response = await sut.execute(UploadMyDocumentRequest(filename="contract.pdf", content=_PDF_BYTES))

    document = repository.added[0]
    assert response == {
        "id": document.id_,
        "filename": "contract.pdf",
        "content_type": "application/pdf",
        "size_bytes": len(_PDF_BYTES),
        "sha256": hashlib.sha256(_PDF_BYTES).hexdigest(),
        "width": None,
        "height": None,
        "created_at": _NOW.value,
    }


async def test_the_file_is_written_before_the_row_is_committed() -> None:
    # Decision 17: a crash between the two leaves a file no row points at, never a row pointing at
    # no file.
    log: list[str] = []
    sut = _make_sut(
        create_user(),
        file_storage=FakeFileStorage(log),
        repository=FakeUserDocumentRepository(log=log),
        transaction_manager=_RecordingCommit(log),
    )

    await sut.execute(UploadMyDocumentRequest(filename="contract.pdf", content=_PDF_BYTES))

    assert log == ["save", "add", "commit"]


async def test_a_failed_commit_deletes_the_file_it_wrote() -> None:
    log: list[str] = []
    storage = FakeFileStorage(log)
    sut = _make_sut(
        create_user(),
        file_storage=storage,
        repository=FakeUserDocumentRepository(log=log),
        transaction_manager=_FailingTransactionManager(log),
    )

    with pytest.raises(RuntimeError, match="the database went away"):
        await sut.execute(UploadMyDocumentRequest(filename="contract.pdf", content=_PDF_BYTES))

    assert log == ["save", "add", "commit", "delete"]
    assert storage.files == {}


async def test_the_users_row_is_locked_so_two_uploads_cant_both_take_the_last_place() -> None:
    # The count is checked under SELECT ... FOR UPDATE on the user, as CurrentUserService already
    # offers, so a second upload waits until the first has committed and then counts it.
    user = create_user()
    finder = _RecordingAuthzUserFinder(user)
    sut = _make_sut(user, user_finder=finder)

    await sut.execute(UploadMyDocumentRequest(filename="contract.pdf", content=_PDF_BYTES))

    assert finder.for_update_calls == [True]


@pytest.mark.story("FIL.D5.AT.J1.A1")
async def test_a_file_of_a_refused_type_stores_nothing() -> None:
    storage = FakeFileStorage()
    repository = FakeUserDocumentRepository()
    transaction_manager = FakeTransactionManager()
    sut = _make_sut(
        create_user(),
        file_storage=storage,
        file_inspector=FakeFileInspector(refuse=True),
        repository=repository,
        transaction_manager=transaction_manager,
    )

    with pytest.raises(FileRefusedError):
        await sut.execute(UploadMyDocumentRequest(filename="photo.jpg", content=b"<script>alert(1)</script>"))

    assert (storage.files, repository.added, transaction_manager.commit_call_count) == ({}, [], 0)


@pytest.mark.story("FIL.D5.AT.J1.A3")
async def test_a_file_over_the_size_limit_is_refused_before_it_is_inspected() -> None:
    # Too big is refused first, so an oversized file is never handed to Pillow at all.
    storage = FakeFileStorage()
    inspector = FakeFileInspector()
    sut = _make_sut(create_user(), file_storage=storage, file_inspector=inspector)

    with pytest.raises(FileTooLargeError):
        await sut.execute(UploadMyDocumentRequest(filename="huge.pdf", content=b"x" * (_MAX_BYTES + 1)))

    assert (storage.files, inspector.inspected) == ({}, [])


@pytest.mark.story("FIL.D5.AT.J1.A3")
async def test_a_file_exactly_at_the_size_limit_is_accepted() -> None:
    repository = FakeUserDocumentRepository()
    sut = _make_sut(create_user(), repository=repository)

    await sut.execute(UploadMyDocumentRequest(filename="exact.pdf", content=b"x" * _MAX_BYTES))

    assert len(repository.added) == 1


@pytest.mark.story("FIL.D5.AT.J1.A3")
async def test_one_more_document_than_the_limit_is_refused_and_stores_nothing() -> None:
    storage = FakeFileStorage()
    repository = FakeUserDocumentRepository(count=_MAX_DOCUMENTS)
    sut = _make_sut(create_user(), file_storage=storage, repository=repository)

    with pytest.raises(FileCountLimitError):
        await sut.execute(UploadMyDocumentRequest(filename="eleventh.pdf", content=_PDF_BYTES))

    assert (storage.files, repository.added) == ({}, [])


class _RecordingCommit(TransactionManager):
    """Writes "commit" into the same log the storage and repository write into."""

    def __init__(self, log: list[str]) -> None:
        self._log = log

    async def commit(self) -> None:
        self._log.append("commit")
