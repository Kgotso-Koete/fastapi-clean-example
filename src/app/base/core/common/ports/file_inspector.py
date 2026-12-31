from abc import abstractmethod
from dataclasses import dataclass
from typing import Protocol

from app.base.core.common.exceptions import BaseError


@dataclass(frozen=True, slots=True, kw_only=True)
class InspectedFile:
    """
    What a file's own bytes say it is (docs/plans/12-file-storage.md, Decisions 13 and 14):
    its type (such as "image/png"), the extension that type gets (".png"), and, for an image,
    its size in pixels. Nothing here comes from the file's name or the browser.
    """

    content_type: str
    extension: str
    width: int | None = None
    height: int | None = None


class FileRefusedError(BaseError):
    """A file whose bytes aren't an allowed type, or an image too large to open safely."""


class FileInspector(Protocol):
    """
    Port for deciding a file's type from its content (docs/plans/12-file-storage.md, Decisions 3,
    13 and 14; FIL.D5.AT.J1.A1). Base owns it, beside EmailSender; shared supplies the adapter.
    It only reads: the bytes it is given are stored exactly as they came (Decision 8), and
    `bytes` can't be changed anyway.
    """

    @abstractmethod
    def inspect_image(self, content: bytes) -> InspectedFile:
        """A JPEG, PNG or WebP that opens as one, within the pixel cap; otherwise FileRefusedError."""

    @abstractmethod
    def inspect_document(self, content: bytes) -> InspectedFile:
        """A PDF, or an image as `inspect_image` accepts it; otherwise FileRefusedError."""
