from abc import abstractmethod
from datetime import datetime
from typing import Protocol, TypedDict
from uuid import UUID

from app.base.core.common.entities.types_ import UserId


class UserDocumentQm(TypedDict):
    # A document's fields (docs/plans/12-file-storage.md, "The fields each file has"). Never its
    # storage key: where a file lives is the storage's business (Decision 9). Its download link is
    # built by the route.
    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    created_at: datetime


class ListUserDocumentsQm(TypedDict):
    # No paging: at most STORAGE_DOCUMENTS_MAX documents, 10 by default (Decision 6).
    documents: list[UserDocumentQm]


class UserDocumentDownloadQm(TypedDict):
    # What a download needs from the row: where the bytes are, the name a browser saves them as,
    # and the type detected at upload. Used inside the app only, never returned as it stands.
    storage_key: str
    filename: str
    content_type: str


class UserDocumentReader(Protocol):
    """A user's private documents, for the queries that read them (docs/plans/12-file-storage.md, Step 6)."""

    @abstractmethod
    async def list_by_user(self, user_id: UserId) -> ListUserDocumentsQm:
        """That user's documents only, newest first (FIL.D3.US.J2.A2)."""
        ...

    @abstractmethod
    async def get_download_for_user(self, document_id: UUID, user_id: UserId) -> UserDocumentDownloadQm | None:
        """
        A document's download details, only if it is that user's: the owner is part of the lookup
        itself, so another user's document never comes back (FIL.D5.AT.J2.A1).
        """
        ...
