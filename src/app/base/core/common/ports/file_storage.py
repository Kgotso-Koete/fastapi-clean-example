from abc import abstractmethod
from dataclasses import dataclass
from typing import Protocol

from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.common.value_objects.stored_file_name import StoredFileName


@dataclass(frozen=True, slots=True, kw_only=True)
class FileContent:
    """
    A private file's bytes, for the app to send itself (the disk adapter). On S3 or R2 the
    download is a short-lived link to redirect to instead (DownloadLink, below;
    docs/plans/12-file-storage.md, Decision 16).
    """

    content: bytes


@dataclass(frozen=True, slots=True, kw_only=True)
class DownloadLink:
    """
    Where a private file can be fetched for a short while (the S3 adapter: a presigned link valid
    for STORAGE_SIGNED_URL_TTL_S seconds; docs/plans/12-file-storage.md, Decision 16). The download
    route redirects to it once it has checked who asks, so the bytes never pass through the app.
    """

    url: str


@dataclass(frozen=True, slots=True, kw_only=True)
class FileLimits:
    """
    The limits every owner's uploads share (docs/plans/12-file-storage.md, Decisions 6 and 37): the
    largest image and document, and how many documents one owner may hold. Shared builds it from its
    StorageSettings, so a module's provider, which may not import shared, still reads the same
    numbers. A limit that belongs to one owner, such as how many images an organization holds, stays
    in that owner's own settings.
    """

    image_max_bytes: int
    document_max_bytes: int
    documents_max: int


class FileStorage(Protocol):
    """
    Port for storing files (docs/plans/12-file-storage.md, Decisions 3, 9 and 27). Base owns it,
    beside EmailSender; shared supplies the adapters: the server's disk by default, AWS S3 or
    Cloudflare R2 by configuration. It deals in storage keys only, never folders or buckets: a
    key's first part says whether the file is public or private.
    """

    @abstractmethod
    async def save(
        self,
        key: StorageKey,
        content: bytes,
        content_type: str,
        *,
        # The name a private download is saved as. Stored on the object by the S3 adapter; the
        # disk adapter's download route takes it from the file's row instead.
        download_name: StoredFileName | None = None,
    ) -> None:
        """Write the file's bytes, unchanged, at its key."""

    @abstractmethod
    async def delete(self, key: StorageKey) -> None:
        """Delete one file; a file already gone is not an error (Decision 17)."""

    @abstractmethod
    async def delete_owner(self, owner_folder: str) -> None:
        """Delete every file under an owner's folder, such as `users/<id>`, public and private (Decision 18)."""

    @abstractmethod
    def public_url(self, key: StorageKey) -> str:
        """The link a public file opens at, without logging in (Decision 15). Refuses a private key."""

    @abstractmethod
    async def private_download(self, key: StorageKey) -> FileContent | DownloadLink:
        """
        A private file, for its download route to send once it has checked who asks (Decision 16):
        its bytes, or a short-lived link to redirect to, whichever the backend gives.
        """
