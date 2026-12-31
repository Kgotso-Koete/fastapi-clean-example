import re
import unicodedata
from dataclasses import dataclass
from typing import ClassVar, Self

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.base import ValueObject


@dataclass(frozen=True, slots=True, repr=False)
class StoredFileName(ValueObject):
    """
    The cleaned name of a stored file: shown in lists and used to name a download, and nothing
    else (docs/plans/12-file-storage.md, Decision 12; FIL.D5.AT.J1.A2).

    Where a file is stored never comes from this name: every file gets a random storage key.
    So this name can't steer a file outside its folder or over another file; the cleaning only
    keeps what a person sees, and what a browser saves a download as, tidy and harmless.

    Two ways in:
    - `from_upload(sent_name, extension)` cleans the name a person sent, by rules taken from
      Zulip's `sanitize_name` (zerver/lib/upload/__init__.py, Apache 2.0) and the OWASP File
      Upload Cheat Sheet's "Filename Safety" section.
    - `StoredFileName(value)` only checks a name that is already clean, such as one loaded
      back from the database, and refuses anything else rather than quietly changing it.
    """

    MAX_LEN: ClassVar[int] = 100

    # What a name may hold once cleaned: Unicode letters and digits (`\w` also matches the
    # underscore), dots and hyphens. Spaces never survive cleaning: they become hyphens.
    PATTERN_ALLOWED_CHARS: ClassVar[re.Pattern[str]] = re.compile(r"^[\w.-]+$")
    # The characters cleaning removes: anything that isn't a letter, digit, underscore,
    # whitespace, dot or hyphen (a colon, a slash, a question mark...).
    PATTERN_DISALLOWED_CHARS: ClassVar[re.Pattern[str]] = re.compile(r"[^\w\s.-]")
    # Runs of whitespace and hyphens, each turned into one hyphen.
    PATTERN_SPACES_AND_HYPHENS: ClassVar[re.Pattern[str]] = re.compile(r"[-\s]+")
    # A name made of nothing usable is stored as this, with the detected extension.
    FALLBACK_STEM: ClassVar[str] = "file"

    value: str

    def __post_init__(self) -> None:
        self._validate(self.value)

    @classmethod
    def from_upload(cls, sent_name: str, extension: str) -> Self:
        """
        Clean the name sent with an upload. `extension` (such as ".pdf") is the one detected
        from the file's content, and replaces whatever the sent name ended with, so
        `invoice.html` that is really a PDF is kept as `invoice.pdf` (FIL.D5.AT.J1.A1).
        """
        # 1. Keep only the part after the last slash or backslash: a name never carries a path.
        name = re.split(r"[/\\]", sent_name)[-1]
        # 2. NFKC normalisation, so one name is always written the same way: an "e" followed by
        #    a combining accent becomes the single letter "é", and full-width letters plain ones.
        name = unicodedata.normalize("NFKC", name)
        # 3. Drop the sent extension; the detected one goes back on at the end.
        stem = name.rpartition(".")[0] if "." in name else name
        # 4. Remove characters outside the allow list, then join runs of spaces and hyphens.
        stem = cls.PATTERN_DISALLOWED_CHARS.sub("", stem)
        stem = cls.PATTERN_SPACES_AND_HYPHENS.sub("-", stem)
        # 5. No leading dot (a hidden file on Unix) or hyphen (read as a command-line option).
        stem = stem.lstrip(".-")
        # 6. Nothing usable left: a generic name, so the download still has one.
        stem = stem or cls.FALLBACK_STEM
        # 7. Cut to the limit, keeping the extension whole.
        stem = stem[: cls.MAX_LEN - len(extension)]
        # The constructor checks the result too, so a strange extension can't make it unclean.
        return cls(stem + extension)

    @classmethod
    def _validate(cls, value: str) -> None:
        if not 1 <= len(value) <= cls.MAX_LEN:
            raise BusinessTypeError(f"{cls.__name__} must be between 1 and {cls.MAX_LEN} characters.")
        if not cls.PATTERN_ALLOWED_CHARS.fullmatch(value):
            raise BusinessTypeError(
                f"{cls.__name__} can only contain letters, digits, dots (.), hyphens (-) and underscores (_)."
            )
        if value.startswith((".", "-")):
            raise BusinessTypeError(f"{cls.__name__} cannot start with a dot (.) or a hyphen (-).")
