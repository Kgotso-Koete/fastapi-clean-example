from typing import ClassVar

from app.base.core.common.exceptions import BaseError

# Refusals shared by every upload and download (docs/plans/12-file-storage.md, Decisions 5 and 6):
# a user's documents now, and a user's picture and an organization's images and documents later.
# In core/common, so both the commands and the queries may raise them (the CQRS import contracts).
# A file of a type that isn't allowed is FileRefusedError, beside the FileInspector port that
# decides it.


class FileTooLargeError(BaseError):
    """A file over its size limit (FIL.D5.AT.J1.A3): answered with 413, and nothing is stored."""

    default_message: ClassVar[str] = "This file is too large."


class FileCountLimitError(BaseError):
    """An owner already holding as many files of this kind as allowed: answered with 409."""

    default_message: ClassVar[str] = "You have reached the maximum number of files of this kind."


class UserDocumentNotFoundError(BaseError):
    """
    No document with that id among the current user's own: answered with 404. Someone else's
    document gets exactly this too, so nobody learns another user's document exists
    (FIL.D5.AT.J2.A1).
    """

    default_message: ClassVar[str] = "Document not found."


class UserImageNotFoundError(BaseError):
    """No image with that id in the current user's `images` field: answered with 404."""

    default_message: ClassVar[str] = "Image not found."
