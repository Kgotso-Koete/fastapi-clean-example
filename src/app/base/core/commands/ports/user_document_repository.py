from abc import abstractmethod
from typing import Protocol

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.entities.user_document import UserDocument, UserDocumentId


class UserDocumentRepository(Protocol):
    """
    A user's private documents, for the commands that change them (docs/plans/12-file-storage.md,
    Step 6). Transactional: commit required. Its methods are added as the use cases need them.
    """

    @abstractmethod
    def add(self, document: UserDocument) -> None: ...

    @abstractmethod
    async def count_for_user(self, user_id: UserId) -> int:
        """How many documents the user holds, for UploadMyDocument's limit (Decision 6)."""
        ...

    @abstractmethod
    async def get_for_user(self, document_id: UserDocumentId, user_id: UserId) -> UserDocument | None:
        """
        The document with that id, only if it is that user's: the owner is part of the lookup
        itself, so another user's document can never be returned (FIL.D5.AT.J2.A1).
        """
        ...

    @abstractmethod
    async def remove(self, document: UserDocument) -> None: ...
