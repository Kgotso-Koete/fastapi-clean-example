from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.base.core.common.entities.types_ import UserId
from app.base.core.queries.list_my_documents import ListMyDocuments
from app.base.core.queries.ports.user_document_reader import (
    ListUserDocumentsQm,
    UserDocumentDownloadQm,
    UserDocumentQm,
    UserDocumentReader,
)
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_user

# Listing my own documents (docs/plans/12-file-storage.md, Step 6): the reader answers for the
# logged-in user only, newest first, with each document's fields.
pytestmark = pytest.mark.story("FIL.D3.US.J2.A2")

_CONTRACT = UserDocumentQm(
    id=uuid4(),
    filename="employment-contract.pdf",
    content_type="application/pdf",
    size_bytes=153600,
    sha256="9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
    width=None,
    height=None,
    created_at=datetime(2026, 12, 24, 10, 15, tzinfo=UTC),
)


class _FakeUserDocumentReader(UserDocumentReader):
    """Answers a fixed list, and records whose documents it was asked for."""

    def __init__(self, documents: list[UserDocumentQm]) -> None:
        self._documents = documents
        self.list_by_user_calls: list[UserId] = []

    async def list_by_user(self, user_id: UserId) -> ListUserDocumentsQm:
        self.list_by_user_calls.append(user_id)
        return ListUserDocumentsQm(documents=self._documents)

    async def get_download_for_user(self, document_id: UUID, user_id: UserId) -> UserDocumentDownloadQm | None:
        raise NotImplementedError  # the download query's own test covers it


async def test_lists_the_logged_in_users_own_documents() -> None:
    # Never anyone else's: the reader is asked for the current user's documents and nobody else's.
    user = create_user()
    reader = _FakeUserDocumentReader([_CONTRACT])
    sut = ListMyDocuments(current_user_service=create_current_user_service(user), user_document_reader=reader)

    result = await sut.execute()

    assert result == {"documents": [_CONTRACT]}
    assert reader.list_by_user_calls == [user.id_]
