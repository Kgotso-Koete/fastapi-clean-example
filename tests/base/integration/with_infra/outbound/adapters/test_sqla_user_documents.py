import hashlib
from datetime import UTC, datetime

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.entities.user_document import UserDocument
from app.base.core.common.factories.user_document_id_factory import create_user_document_id
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.adapters.sqla_user_document_reader import SqlaUserDocumentReader
from app.base.outbound.adapters.sqla_user_document_repository import SqlaUserDocumentRepository
from app.base.outbound.persistence_sqla.mappings.user import users_table
from tests.base.integration.with_infra.factories import create_user

# A user's private documents in the real Postgres table (docs/plans/12-file-storage.md, Step 6):
# the repository the commands use and the reader the queries use, each built directly on
# it_session, as the password-reset store's tests build theirs. Every lookup includes the owner,
# so another user's document never comes back (FIL.D5.AT.J2.A1). Each test carries the story whose
# criterion it most directly protects (AGENTS.md Clause 8.5).


async def _persist_user(it_session: AsyncSession, it_user_service: UserService) -> UserId:
    # A real users row, for the document's foreign key.
    user = create_user(it_user_service)
    it_session.add(user)
    await it_session.commit()
    return user.id_


def _document(user_id: UserId, *, uploaded_at: datetime, content: bytes = b"%PDF-1.7\n a contract") -> UserDocument:
    return UserDocument(
        id_=create_user_document_id(),
        user_id=user_id,
        stored_file=StoredFile(
            storage_key=StorageKey.new(StorageVisibility.PRIVATE, f"users/{user_id}/documents", ".pdf"),
            filename=StoredFileName("employment-contract.pdf"),
            content_type="application/pdf",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
        ),
        created_at=UtcDatetime(uploaded_at),
    )


_EARLIER = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
_LATER = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)


@pytest.mark.story("FIL.D3.US.J2.A1")
async def test_a_saved_document_comes_back_whole_for_its_owner_and_is_counted(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner_id = await _persist_user(it_session, it_user_service)
    other_id = await _persist_user(it_session, it_user_service)
    document = _document(owner_id, uploaded_at=_EARLIER)
    repository = SqlaUserDocumentRepository(it_session)
    repository.add(document)
    await it_session.commit()
    it_session.expunge_all()  # read it back from the table, not from the session's memory

    found = await repository.get_for_user(document.id_, owner_id)

    assert found is not None
    assert found.stored_file == document.stored_file
    assert found.created_at == document.created_at
    assert await repository.count_for_user(owner_id) == 1
    assert await repository.count_for_user(other_id) == 0


@pytest.mark.story("FIL.D3.US.J2.A1")
async def test_an_image_documents_width_and_height_are_kept(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner_id = await _persist_user(it_session, it_user_service)
    document = UserDocument(
        id_=create_user_document_id(),
        user_id=owner_id,
        stored_file=StoredFile(
            storage_key=StorageKey.new(StorageVisibility.PRIVATE, f"users/{owner_id}/documents", ".png"),
            filename=StoredFileName("scan.png"),
            content_type="image/png",
            size_bytes=4,
            sha256=hashlib.sha256(b"scan").hexdigest(),
            width=1200,
            height=800,
        ),
        created_at=UtcDatetime(_EARLIER),
    )
    repository = SqlaUserDocumentRepository(it_session)
    repository.add(document)
    await it_session.commit()
    it_session.expunge_all()

    found = await repository.get_for_user(document.id_, owner_id)

    assert found is not None
    assert (found.stored_file.width, found.stored_file.height) == (1200, 800)


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_another_users_document_is_never_found(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner_id = await _persist_user(it_session, it_user_service)
    other_id = await _persist_user(it_session, it_user_service)
    document = _document(owner_id, uploaded_at=_EARLIER)
    SqlaUserDocumentRepository(it_session).add(document)
    await it_session.commit()

    assert await SqlaUserDocumentRepository(it_session).get_for_user(document.id_, other_id) is None
    assert await SqlaUserDocumentReader(it_session).get_download_for_user(document.id_, other_id) is None


@pytest.mark.story("FIL.D3.US.J2.A4")
async def test_a_removed_document_is_gone(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner_id = await _persist_user(it_session, it_user_service)
    document = _document(owner_id, uploaded_at=_EARLIER)
    repository = SqlaUserDocumentRepository(it_session)
    repository.add(document)
    await it_session.commit()

    await repository.remove(document)
    await it_session.commit()

    assert await repository.get_for_user(document.id_, owner_id) is None
    assert await repository.count_for_user(owner_id) == 0


@pytest.mark.story("FIL.D3.US.J2.A2")
async def test_the_list_holds_only_the_owners_documents_newest_first(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner_id = await _persist_user(it_session, it_user_service)
    other_id = await _persist_user(it_session, it_user_service)
    older = _document(owner_id, uploaded_at=_EARLIER)
    newer = _document(owner_id, uploaded_at=_LATER, content=b"%PDF-1.7\n a newer one")
    someone_elses = _document(other_id, uploaded_at=_LATER)
    repository = SqlaUserDocumentRepository(it_session)
    for document in (older, newer, someone_elses):
        repository.add(document)
    await it_session.commit()

    result = await SqlaUserDocumentReader(it_session).list_by_user(owner_id)

    assert [d["id"] for d in result["documents"]] == [newer.id_, older.id_]
    assert result["documents"][0] == {
        "id": newer.id_,
        "filename": "employment-contract.pdf",
        "content_type": "application/pdf",
        "size_bytes": newer.stored_file.size_bytes,
        "sha256": newer.stored_file.sha256,
        "width": None,
        "height": None,
        "created_at": _LATER,
    }


@pytest.mark.story("FIL.D3.US.J2.A3")
async def test_the_download_details_name_where_the_owners_file_is(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner_id = await _persist_user(it_session, it_user_service)
    document = _document(owner_id, uploaded_at=_EARLIER)
    SqlaUserDocumentRepository(it_session).add(document)
    await it_session.commit()

    download = await SqlaUserDocumentReader(it_session).get_download_for_user(document.id_, owner_id)

    assert download == {
        "storage_key": document.stored_file.storage_key.value,
        "filename": "employment-contract.pdf",
        "content_type": "application/pdf",
    }


@pytest.mark.story("FIL.D6.SY.J1.A1")
async def test_a_deleted_accounts_documents_go_with_it(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # The rows leave with their owner by ON DELETE CASCADE (Decision 18); the files themselves are
    # deleted by Step 10's handler.
    owner_id = await _persist_user(it_session, it_user_service)
    SqlaUserDocumentRepository(it_session).add(_document(owner_id, uploaded_at=_EARLIER))
    await it_session.commit()

    await it_session.execute(delete(users_table).where(users_table.c.id == owner_id))
    await it_session.commit()

    assert await SqlaUserDocumentRepository(it_session).count_for_user(owner_id) == 0
