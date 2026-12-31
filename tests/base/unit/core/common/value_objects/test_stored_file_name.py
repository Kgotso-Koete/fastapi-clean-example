import pytest

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.stored_file_name import StoredFileName

# The name a person sent with a file is never used to decide where the file is stored
# (docs/plans/12-file-storage.md, Decision 12): every stored file gets a random key instead.
# A cleaned copy of the name is kept only to show in lists and to name a download. These tests
# pin the cleaning rules, taken from Zulip's sanitize_name and the OWASP File Upload Cheat Sheet.
pytestmark = pytest.mark.story("FIL.D5.AT.J1.A2")


# --- Cleaning a name sent with an upload: StoredFileName.from_upload(sent_name, extension) ---
# `extension` is the one detected from the file's content (Decision 12), never the sent name's.


@pytest.mark.parametrize(
    ("sent_name", "expected"),
    [
        # Only the part after the last slash is kept, so a name can't carry a path.
        pytest.param("../../etc/passwd.pdf", "passwd.pdf", id="unix_path"),
        # Windows browsers have sent full paths with backslashes.
        pytest.param("..\\..\\boot.pdf", "boot.pdf", id="windows_path"),
    ],
)
def test_drops_path_parts(sent_name: str, expected: str) -> None:
    assert StoredFileName.from_upload(sent_name, ".pdf").value == expected


@pytest.mark.parametrize(
    ("sent_name", "expected"),
    [
        # A leading dot would make a hidden file on Unix (OWASP: "reject leading periods").
        pytest.param(".hidden.pdf", "hidden.pdf", id="leading_dot"),
        # A leading hyphen could be read as a command-line option (OWASP: "Reject a leading hyphen").
        pytest.param("-rf.pdf", "rf.pdf", id="leading_hyphen"),
    ],
)
def test_strips_leading_dots_and_hyphens(sent_name: str, expected: str) -> None:
    assert StoredFileName.from_upload(sent_name, ".pdf").value == expected


def test_removes_characters_outside_the_allow_list() -> None:
    # Only letters, digits, spaces, dots, hyphens and underscores are kept; a colon is not.
    assert StoredFileName.from_upload("report:final.pdf", ".pdf").value == "reportfinal.pdf"


@pytest.mark.parametrize(
    ("sent_name", "expected"),
    [
        # Letters in any language are kept; runs of spaces and hyphens become one hyphen.
        pytest.param("Café  menu - final.pdf", "Café-menu-final.pdf", id="accented_and_spaces"),
        # NFKC normalisation: an "e" followed by a combining accent becomes the single letter "é",
        # so the same name is always stored the same way.
        pytest.param("Re\u0301sume\u0301 2026.pdf", "R\u00e9sum\u00e9-2026.pdf", id="combining_accent"),
    ],
)
def test_keeps_letters_in_any_language_and_joins_spaces_with_hyphens(sent_name: str, expected: str) -> None:
    assert StoredFileName.from_upload(sent_name, ".pdf").value == expected


def test_cuts_a_long_name_to_the_limit_keeping_the_extension() -> None:
    cleaned = StoredFileName.from_upload("a" * 300 + ".pdf", ".pdf").value

    assert len(cleaned) == StoredFileName.MAX_LEN
    assert cleaned.endswith(".pdf")


def test_a_name_with_nothing_left_becomes_file() -> None:
    assert StoredFileName.from_upload("???.pdf", ".pdf").value == "file.pdf"


@pytest.mark.story("FIL.D5.AT.J1.A1")
@pytest.mark.parametrize(
    ("sent_name", "detected_extension", "expected"),
    [
        # A file named like a web page that is really a PDF is kept with the PDF's extension.
        pytest.param("invoice.html", ".pdf", "invoice.pdf", id="extension_replaced"),
        # A name with no extension gets the detected one.
        pytest.param("photo", ".jpg", "photo.jpg", id="extension_added"),
    ],
)
def test_the_extension_is_the_detected_type(sent_name: str, detected_extension: str, expected: str) -> None:
    assert StoredFileName.from_upload(sent_name, detected_extension).value == expected


# --- Checking a name that is already clean: StoredFileName(value) ---
# A name loaded back from the database is checked, never changed, so a bad value stored by
# some other route can't slip through unnoticed.


def test_accepts_a_clean_name() -> None:
    assert StoredFileName("passwd.pdf").value == "passwd.pdf"


def test_a_cleaned_name_is_accepted_as_clean() -> None:
    cleaned = StoredFileName.from_upload("../My  Report:2026.pdf", ".pdf")

    assert StoredFileName(cleaned.value) == cleaned


@pytest.mark.parametrize(
    "value",
    [
        pytest.param("", id="empty"),
        pytest.param("../x.pdf", id="path"),
        pytest.param(".x.pdf", id="leading_dot"),
        pytest.param("-x.pdf", id="leading_hyphen"),
        pytest.param("a:b.pdf", id="colon"),
        pytest.param("a b.pdf", id="space"),
        pytest.param("a" * (StoredFileName.MAX_LEN - 3) + ".pdf", id="too_long"),
    ],
)
def test_rejects_a_name_that_is_not_clean(value: str) -> None:
    with pytest.raises(BusinessTypeError):
        StoredFileName(value)
