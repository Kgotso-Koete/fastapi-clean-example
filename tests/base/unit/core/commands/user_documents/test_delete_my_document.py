import pytest

from app.base.core.commands.delete_my_document import DeleteMyDocument, DeleteMyDocumentRequest
from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.common.entities.user import User
from app.base.core.common.file_exceptions import UserDocumentNotFoundError
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager
from tests.base.unit.core.commands.user_documents.factories import (
    FakeFileStorage,
    FakeUserDocumentRepository,
    make_user_document,
)
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_user

# Deleting one of my own documents (docs/plans/12-file-storage.md, Step 6; Decision 17).
pytestmark = pytest.mark.story("FIL.D3.US.J2.A4")


class _RecordingCommit(TransactionManager):
    """Writes "commit" into the same log the storage and repository write into."""

    def __init__(self, log: list[str]) -> None:
        self._log = log

    async def commit(self) -> None:
        self._log.append("commit")


def _make_sut(
    user: User,
    repository: FakeUserDocumentRepository,
    *,
    file_storage: FakeFileStorage | None = None,
    transaction_manager: TransactionManager | None = None,
) -> DeleteMyDocument:
    return DeleteMyDocument(
        current_user_service=create_current_user_service(user),
        user_document_repository=repository,
        file_storage=file_storage or FakeFileStorage(),
        transaction_manager=transaction_manager or FakeTransactionManager(),
    )


async def test_the_row_is_removed_and_committed_then_the_file_is_deleted() -> None:
    # Decision 17: deleting the row first means a crash in between leaves a file no row points at,
    # never a row whose file is gone.
    user = create_user()
    document = make_user_document(user.id_)
    log: list[str] = []
    repository = FakeUserDocumentRepository(documents=[document], log=log)
    storage = FakeFileStorage(log)
    sut = _make_sut(user, repository, file_storage=storage, transaction_manager=_RecordingCommit(log))

    await sut.execute(DeleteMyDocumentRequest(document_id=document.id_))

    assert repository.removed == [document]
    assert storage.deleted == [document.stored_file.storage_key]
    assert log == ["remove", "commit", "delete"]


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_someone_elses_document_looks_as_if_it_doesnt_exist() -> None:
    # natasha's document, asked for by its real id under someone else's login: not found, the same
    # answer as an id that was never issued, so nobody learns another user's document exists.
    owner = create_user()
    someone_else = create_user()
    document = make_user_document(owner.id_)
    repository = FakeUserDocumentRepository(documents=[document])
    storage = FakeFileStorage()
    transaction_manager = FakeTransactionManager()
    sut = _make_sut(someone_else, repository, file_storage=storage, transaction_manager=transaction_manager)

    with pytest.raises(UserDocumentNotFoundError):
        await sut.execute(DeleteMyDocumentRequest(document_id=document.id_))

    assert (repository.removed, storage.deleted, transaction_manager.commit_call_count) == ([], [], 0)


async def test_an_unknown_document_is_not_found() -> None:
    user = create_user()
    sut = _make_sut(user, FakeUserDocumentRepository())

    with pytest.raises(UserDocumentNotFoundError):
        await sut.execute(DeleteMyDocumentRequest(document_id=make_user_document(user.id_).id_))
