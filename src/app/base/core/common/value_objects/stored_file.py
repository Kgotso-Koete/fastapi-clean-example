import re
from dataclasses import dataclass
from typing import ClassVar

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.base import ValueObject
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.common.value_objects.stored_file_name import StoredFileName


@dataclass(frozen=True, slots=True, repr=False)
class StoredFile(ValueObject):
    """
    What every stored file has in common, whoever owns it (docs/plans/12-file-storage.md,
    Decision 25): a profile picture, an organization's image and a private document are each a
    StoredFile plus what is special to their owner (an id, a position, who uploaded it). A later
    module, such as billing, attaches files with the same seven facts.

    - `storage_key`: where the file is (public or private, its owner's folder, a random name).
    - `filename`: the cleaned name the uploader sent, with the detected type's extension.
    - `content_type`: the type detected from the file's own bytes, such as "image/jpeg". Which
      types are accepted is the upload's rule (the FileInspector), not this value's.
    - `size_bytes`: the stored file's exact size, equal to the uploaded file's.
    - `sha256`: the SHA-256 fingerprint of the stored bytes, the proof nothing was changed
      (Decision 8): a download hashes to the same value.
    - `width` and `height`: an image's size in pixels; both missing for a PDF.

    Only plain values and two small value objects: nesting stops here (Decision 26).
    """

    # 64 lowercase hexadecimal characters, the form hashlib's hexdigest() writes, so two
    # fingerprints of the same bytes always compare equal.
    PATTERN_SHA256: ClassVar[re.Pattern[str]] = re.compile(r"^[0-9a-f]{64}$")

    storage_key: StorageKey
    filename: StoredFileName
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None = None
    height: int | None = None

    def __post_init__(self) -> None:
        # An empty upload is refused before it is stored, so a stored file always has bytes.
        if self.size_bytes <= 0:
            raise BusinessTypeError(f"{type(self).__name__} size must be more than 0 bytes.")
        if not self.PATTERN_SHA256.fullmatch(self.sha256):
            raise BusinessTypeError(f"{type(self).__name__} sha256 must be 64 lowercase hexadecimal characters.")
        # An image has both a width and a height; any other file has neither.
        if (self.width is None) != (self.height is None):
            raise BusinessTypeError(f"{type(self).__name__} must have both a width and a height, or neither.")
        if self.width is not None and self.height is not None and (self.width <= 0 or self.height <= 0):
            raise BusinessTypeError(f"{type(self).__name__} width and height must be more than 0 pixels.")
