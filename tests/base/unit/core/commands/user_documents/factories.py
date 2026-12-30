import hashlib
from datetime import UTC, datetime

from app.base.core.commands.ports.user_document_repository import UserDocumentRepository
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.entities.user_document import UserDocument, UserDocumentId
from app.base.core.common.factories.user_document_id_factory import create_user_document_id
from app.base.core.common.ports.file_inspector import FileInspector, FileRefusedError, InspectedFile
from app.base.core.common.ports.file_storage import FileContent, FileStorage
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime

# Shared fakes for the unit tests of a user's own documents (docs/plans/12-file-storage.md, Step 6):
# uploading, deleting, listing and downloading. Each records what it was asked to do, and a shared
# `log` lets a test check the ORDER of a file write, a row and a commit (Decision 17).

PDF = InspectedFile(content_type="application/pdf", extension=".pdf")
# A profile picture's inspection (Step 7).
JPEG = InspectedFile(content_type="image/jpeg", extension=".jpg", width=1200, height=800)


def make_user_document(user_id: UserId, content: bytes = b"%PDF-1.7\n a stored document") -> UserDocument:
    """A stored PDF of the given user's, as UploadMyDocument would have recorded it."""
    return UserDocument(
        id_=create_user_document_id(),
        user_id=user_id,
        stored_file=StoredFile(
            storage_key=StorageKey.new(StorageVisibility.PRIVATE, f"users/{user_id}/documents", ".pdf"),
            filename=StoredFileName("contract.pdf"),
            content_type="application/pdf",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
        ),
        created_at=UtcDatetime(datetime(2026, 12, 24, 9, 0, tzinfo=UTC)),
    )


class FakeFileStorage(FileStorage):
    """Keeps saved files in a dict, by key, and records each delete."""

    def __init__(self, log: list[str] | None = None) -> None:
        self.files: dict[StorageKey, bytes] = {}
        self.download_names: dict[StorageKey, StoredFileName | None] = {}
        self.deleted: list[StorageKey] = []
        # The owner folders delete_owner was asked to clear (Decision 18; Step 10).
        self.deleted_owners: list[str] = []
        self._log = log if log is not None else []

    async def save(
        self,
        key: StorageKey,
        content: bytes,
        content_type: str,
        *,
        download_name: StoredFileName | None = None,
    ) -> None:
        self._log.append("save")
        self.files[key] = content
        self.download_names[key] = download_name

    async def delete(self, key: StorageKey) -> None:
        self._log.append("delete")
        self.deleted.append(key)
        self.files.pop(key, None)

    async def delete_owner(self, owner_folder: str) -> None:
        self._log.append("delete_owner")
        self.deleted_owners.append(owner_folder)

    def public_url(self, key: StorageKey) -> str:
        # As the disk adapter answers (Decision 15): the app's own files route, then the key.
        return f"/files/{key.value}"

    async def private_download(self, key: StorageKey) -> FileContent:
        return FileContent(content=self.files[key])


class FakeFileInspector(FileInspector):
    """Answers every document with a fixed result, or refuses it, whatever the bytes."""

    def __init__(self, result: InspectedFile = PDF, *, refuse: bool = False) -> None:
        self._result = result
        self._refuse = refuse
        self.inspected: list[bytes] = []

    def inspect_document(self, content: bytes) -> InspectedFile:
        self.inspected.append(content)
        if self._refuse:
            raise FileRefusedError("Only PDF documents and JPEG, PNG and WebP images are accepted.")
        return self._result

    def inspect_image(self, content: bytes) -> InspectedFile:
        self.inspected.append(content)
        if self._refuse:
            raise FileRefusedError("Only JPEG, PNG and WebP images are accepted.")
        return self._result


class FakeUserDocumentRepository(UserDocumentRepository):
    """
    Records each document added and removed, answers a fixed count for any user, and finds a
    document only among its own owner's, as the real query filters by owner.
    """

    def __init__(
        self,
        *,
        count: int = 0,
        documents: list[UserDocument] | None = None,
        log: list[str] | None = None,
    ) -> None:
        self.added: list[UserDocument] = []
        self.removed: list[UserDocument] = []
        self._count = count
        self._documents = documents or []
        self._log = log if log is not None else []

    def add(self, document: UserDocument) -> None:
        self._log.append("add")
        self.added.append(document)

    async def count_for_user(self, user_id: UserId) -> int:
        return self._count

    async def get_for_user(self, document_id: UserDocumentId, user_id: UserId) -> UserDocument | None:
        return next((d for d in self._documents if d.id_ == document_id and d.user_id == user_id), None)

    async def remove(self, document: UserDocument) -> None:
        self._log.append("remove")
        self.removed.append(document)
