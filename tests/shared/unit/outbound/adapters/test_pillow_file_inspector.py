from collections.abc import Callable
from io import BytesIO

import pytest
from PIL import Image

from app.base.core.common.ports.file_inspector import FileRefusedError, InspectedFile
from app.shared.outbound.adapters.pillow_file_inspector import PillowFileInspector

# A file's type is decided by its own bytes, never by its name or what the browser says it is
# (docs/plans/12-file-storage.md, Decisions 13 and 14). The inspector never sees the file's name
# at all, so a script named photo.jpg is judged by what it is. Every test file is made here, by
# Pillow or by hand, so the tests need nothing on disk.
pytestmark = pytest.mark.story("FIL.D5.AT.J1.A1")

inspector = PillowFileInspector()

# A minimal PDF: only its first bytes matter to the inspector (Decision 14).
PDF_BYTES = b"%PDF-1.7\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"


def image_bytes(image_format: str, size: tuple[int, int] = (12, 8), mode: str = "RGB") -> bytes:
    """A real image file of the given format, made in memory."""
    buffer = BytesIO()
    Image.new(mode, size).save(buffer, format=image_format)
    return buffer.getvalue()


IMAGES = [
    pytest.param("JPEG", "image/jpeg", ".jpg", id="jpeg"),
    pytest.param("PNG", "image/png", ".png", id="png"),
    pytest.param("WEBP", "image/webp", ".webp", id="webp"),
]


# --- What is accepted ---


@pytest.mark.story("FIL.D1.US.J1.A1")
@pytest.mark.parametrize(("image_format", "content_type", "extension"), IMAGES)
def test_an_image_is_accepted_with_its_type_extension_and_size(
    image_format: str, content_type: str, extension: str
) -> None:
    inspected = inspector.inspect_image(image_bytes(image_format))

    assert inspected == InspectedFile(content_type=content_type, extension=extension, width=12, height=8)


@pytest.mark.story("FIL.D3.US.J2.A1")
def test_a_pdf_is_accepted_as_a_document_with_no_width_or_height() -> None:
    assert inspector.inspect_document(PDF_BYTES) == InspectedFile(content_type="application/pdf", extension=".pdf")


@pytest.mark.story("FIL.D3.US.J2.A1")
@pytest.mark.parametrize(("image_format", "content_type", "extension"), IMAGES)
def test_an_image_is_accepted_as_a_document_with_its_size(image_format: str, content_type: str, extension: str) -> None:
    inspected = inspector.inspect_document(image_bytes(image_format))

    assert inspected == InspectedFile(content_type=content_type, extension=extension, width=12, height=8)


# --- What is refused, whatever the file is called ---

INSPECTIONS = [
    pytest.param(inspector.inspect_image, id="as_image"),
    pytest.param(inspector.inspect_document, id="as_document"),
]

NOT_ALLOWED = [
    pytest.param(b"", id="empty"),
    # A text file sent as photo.jpg: the name never reaches the inspector.
    pytest.param(b"just some text, sent as photo.jpg", id="text"),
    # SVG and HTML can carry script that a browser runs (Zulip's zerver/lib/mime_types.py).
    pytest.param(b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', id="svg"),
    pytest.param(b"<!DOCTYPE html><html><script>alert(1)</script></html>", id="html"),
    # A real image, but not one of the three formats allowed.
    pytest.param(image_bytes("GIF"), id="gif"),
    # "%PDF-" anywhere but the very start doesn't make a PDF.
    pytest.param(b"hello %PDF-1.7", id="pdf_marker_not_first"),
]


@pytest.mark.parametrize("inspect", INSPECTIONS)
@pytest.mark.parametrize("content", NOT_ALLOWED)
def test_a_file_outside_the_allow_list_is_refused(inspect: Callable[[bytes], InspectedFile], content: bytes) -> None:
    with pytest.raises(FileRefusedError):
        inspect(content)


def test_a_pdf_is_not_an_image() -> None:
    # Documents may be PDFs; images may not (Decision 13).
    with pytest.raises(FileRefusedError):
        inspector.inspect_image(PDF_BYTES)


@pytest.mark.parametrize("inspect", INSPECTIONS)
def test_a_file_that_only_starts_like_an_image_is_refused(inspect: Callable[[bytes], InspectedFile]) -> None:
    # A real PNG's first half: its header says PNG, but the image can't be read to the end. An
    # image must open as one, not merely start like one (FIL.D5.AT.J1.A1).
    whole = image_bytes("PNG", size=(64, 64))

    with pytest.raises(FileRefusedError):
        inspect(whole[: len(whole) // 2])


# --- The pixel cap: a small file claiming an enormous picture (FIL.D5.AT.J1.A3) ---


@pytest.mark.story("FIL.D5.AT.J1.A3")
@pytest.mark.parametrize("inspect", INSPECTIONS)
def test_an_image_over_the_pixel_cap_is_refused(inspect: Callable[[bytes], InspectedFile]) -> None:
    # 8000 x 4200 = 33,600,000 pixels, just over the cap of 33,177,600 (an 8K picture; Decision 13).
    # One bit per pixel compresses to a few kilobytes: exactly how a "decompression bomb" fits
    # under the upload size limit while claiming far more memory once decoded.
    with pytest.raises(FileRefusedError):
        inspect(image_bytes("PNG", size=(8000, 4200), mode="1"))


@pytest.mark.story("FIL.D5.AT.J1.A3")
def test_an_image_exactly_at_the_pixel_cap_is_accepted() -> None:
    side = 5760  # 5760 x 5760 = 33,177,600, the cap itself
    assert side * side == PillowFileInspector.MAX_PIXELS

    inspected = inspector.inspect_image(image_bytes("PNG", size=(side, side), mode="1"))

    assert (inspected.width, inspected.height) == (side, side)
