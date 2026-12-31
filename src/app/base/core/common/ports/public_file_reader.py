from abc import abstractmethod
from dataclasses import dataclass
from typing import ClassVar, Protocol

from app.base.core.common.exceptions import BaseError
from app.base.core.common.value_objects.storage_key import StorageKey


@dataclass(frozen=True, slots=True, kw_only=True)
class PublicFile:
    """A public picture's bytes and type, for the app's own files route to send (Decision 15)."""

    content: bytes
    content_type: str


class PublicFileNotFoundError(BaseError):
    """
    No public picture at that key: answered with 404. A private file, a file of a type pictures are
    never stored as, and a file that isn't there all get exactly this, so the files route never
    tells anyone which one they hit, or that a private file exists (FIL.D5.AT.J2.A1).
    """

    default_message: ClassVar[str] = "File not found."


class PublicFileReader(Protocol):
    """
    Port for reading a public picture, and nothing else (docs/plans/12-file-storage.md,
    Decision 35). Only the disk backend needs it: there the app serves `public/` itself, at
    `GET /files/{key}` (Decision 15), while on S3 or R2 the bucket's own address serves pictures.

    Apart from FileStorage on purpose: the files route answers anyone, logged in or not, so it gets
    a method that can't read a private file, rather than FileStorage's `private_download` and a
    check of its own in the route.
    """

    @abstractmethod
    async def read_public(self, key: StorageKey) -> PublicFile:
        """
        The picture at `key`, with the type its extension names. Raises PublicFileNotFoundError
        for a key not under `public/`, an extension other than a picture's, or a missing file.
        """
