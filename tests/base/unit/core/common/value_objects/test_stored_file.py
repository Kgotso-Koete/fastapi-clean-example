import pytest

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName

# What every stored file has in common, whoever owns it (docs/plans/12-file-storage.md,
# Decision 25): the same seven facts for a profile picture, an organization's image or a
# private document, so a later module (billing, say) attaches files the same way. These are the
# fields the stories list for an image and a document (FIL.D1.US.J1.A1, FIL.D3.US.J2.A1).
pytestmark = [pytest.mark.story("FIL.D1.US.J1.A1"), pytest.mark.story("FIL.D3.US.J2.A1")]

TONY_PICTURE_KEY = StorageKey("public/users/e0000000-0000-4000-8000-000000000012/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg")
NATASHA_CONTRACT_KEY = StorageKey(
    "private/users/e0000000-0000-4000-8000-000000000013/documents/Mw4Tq9Zc1RbXk7Ls2Hd8Vn0e.pdf"
)
# The SHA-256 fingerprint of the stored bytes: 64 lowercase hexadecimal characters.
A_SHA256 = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"


def test_holds_an_images_seven_facts() -> None:
    picture = StoredFile(
        storage_key=TONY_PICTURE_KEY,
        filename=StoredFileName("tony-at-the-lab.jpg"),
        content_type="image/jpeg",
        size_bytes=482113,
        sha256=A_SHA256,
        width=1200,
        height=800,
    )

    assert picture.storage_key == TONY_PICTURE_KEY
    assert picture.filename == StoredFileName("tony-at-the-lab.jpg")
    assert picture.content_type == "image/jpeg"
    assert picture.size_bytes == 482113
    assert picture.sha256 == A_SHA256
    assert (picture.width, picture.height) == (1200, 800)


def test_a_pdf_has_no_width_or_height() -> None:
    contract = StoredFile(
        storage_key=NATASHA_CONTRACT_KEY,
        filename=StoredFileName("employment-contract.pdf"),
        content_type="application/pdf",
        size_bytes=153600,
        sha256=A_SHA256,
    )

    assert (contract.width, contract.height) == (None, None)


def make_contract(
    *,
    size_bytes: int = 153600,
    sha256: str = A_SHA256,
    width: int | None = None,
    height: int | None = None,
) -> StoredFile:
    # Every fact but the one under test is valid, so only that fact can cause a refusal.
    return StoredFile(
        storage_key=NATASHA_CONTRACT_KEY,
        filename=StoredFileName("employment-contract.pdf"),
        content_type="application/pdf",
        size_bytes=size_bytes,
        sha256=sha256,
        width=width,
        height=height,
    )


@pytest.mark.parametrize("size_bytes", [pytest.param(0, id="zero"), pytest.param(-1, id="negative")])
def test_rejects_a_size_of_zero_or_less(size_bytes: int) -> None:
    # An empty upload is refused before it is stored, so a stored file always has bytes.
    with pytest.raises(BusinessTypeError):
        make_contract(size_bytes=size_bytes)


@pytest.mark.parametrize(
    "sha256",
    [
        pytest.param(A_SHA256[:-1], id="63_characters"),
        pytest.param(A_SHA256 + "0", id="65_characters"),
        pytest.param("g" * 64, id="not_hexadecimal"),
        # Always written in lowercase, so two fingerprints of the same bytes compare equal.
        pytest.param(A_SHA256.upper(), id="uppercase"),
    ],
)
def test_rejects_a_sha256_that_is_not_64_lowercase_hexadecimal_characters(sha256: str) -> None:
    with pytest.raises(BusinessTypeError):
        make_contract(sha256=sha256)


@pytest.mark.parametrize(
    ("width", "height"),
    [
        pytest.param(1200, None, id="width_without_height"),
        pytest.param(None, 800, id="height_without_width"),
        pytest.param(0, 800, id="zero_width"),
        pytest.param(1200, -1, id="negative_height"),
    ],
)
def test_rejects_a_width_and_height_that_are_not_both_positive_or_both_missing(
    width: int | None, height: int | None
) -> None:
    with pytest.raises(BusinessTypeError):
        make_contract(width=width, height=height)
