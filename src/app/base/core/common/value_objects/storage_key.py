import re
import secrets
from dataclasses import dataclass
from enum import StrEnum
from typing import ClassVar, Self

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.base import ValueObject


class StorageVisibility(StrEnum):
    """
    Whether a stored file opens for anyone with its link (`public`: images) or only through the
    app's download route after it checks who is asking (`private`: documents). It is always a
    key's first part (docs/plans/12-file-storage.md, Decision 27): a folder on disk, a bucket on
    S3 or R2 (Decision 11).
    """

    PUBLIC = "public"
    PRIVATE = "private"


@dataclass(frozen=True, slots=True, repr=False)
class StorageKey(ValueObject):
    """
    The address of one stored file: its visibility, its owner's folder, then a random name with
    its type's extension, such as `private/users/<user_id>/documents/<random>.pdf`
    (docs/plans/12-file-storage.md, Decisions 12 and 27; FIL.D5.AT.J1.A2).

    It is also the file's path under the disk adapter's folder, so an operator can match a
    database row to a file by eye. The S3 adapter reads the first part as which bucket, and the
    rest as the object's key in it. The domain never says "bucket" (Decision 9).

    Where a file goes never comes from the name a person sent: `new` makes a random name, so one
    upload can't steer a file outside its folder or over another file. The checks below are the
    second line of defence, for a key built from anything else, or loaded from the database.
    """

    # Random bytes in a new file's name: secrets.token_urlsafe(18) gives 24 URL-safe characters,
    # as Zulip's generate_message_upload_path does (zerver/lib/upload/s3.py).
    RANDOM_BYTES: ClassVar[int] = 18
    # Each part between slashes: letters, digits, dots, hyphens and underscores only. That covers
    # UUIDs, token_urlsafe's characters and an extension, and nothing a path could misuse.
    PATTERN_PART: ClassVar[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9._-]+$")
    # The two parts a path gives special meaning to: "." (here) and ".." (the folder above).
    FORBIDDEN_PARTS: ClassVar[frozenset[str]] = frozenset({".", ".."})

    value: str

    def __post_init__(self) -> None:
        self._validate(self.value)

    @classmethod
    def new(cls, visibility: StorageVisibility, owner_folder: str, extension: str) -> Self:
        """
        A key for a new file: `owner_folder` is the owner's folder and the kind of file, such as
        `users/<user_id>/documents`, and `extension` (such as ".pdf") is the type detected from
        the file's content. The constructor checks the result, so a bad owner folder is refused.
        """
        random_name = secrets.token_urlsafe(cls.RANDOM_BYTES)
        return cls(f"{visibility}/{owner_folder}/{random_name}{extension}")

    @classmethod
    def _validate(cls, value: str) -> None:
        # Splitting on "/" turns a leading slash, a trailing slash or "//" into an empty part,
        # so the allow list below refuses all three.
        parts = value.split("/")
        if parts[0] not in set(StorageVisibility):
            raise BusinessTypeError(f"{cls.__name__} must start with 'public/' or 'private/'.")
        if len(parts) < 2:
            raise BusinessTypeError(f"{cls.__name__} must name a file after its visibility.")
        for part in parts:
            if part in cls.FORBIDDEN_PARTS or not cls.PATTERN_PART.fullmatch(part):
                raise BusinessTypeError(
                    f"{cls.__name__} parts can only contain letters, digits, dots (.), hyphens (-) "
                    "and underscores (_), and can't be '.' or '..'."
                )
