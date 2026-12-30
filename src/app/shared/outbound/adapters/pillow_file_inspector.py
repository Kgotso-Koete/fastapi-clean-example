"""
The FileInspector adapter: decides a file's type from its own bytes, with Pillow for images
(docs/plans/12-file-storage.md, Decisions 13 and 14; FIL.D5.AT.J1.A1, FIL.D5.AT.J1.A3).

Pillow "automatically determines the format based on the contents of the file"
(https://pillow.readthedocs.io/en/stable/handbook/tutorial.html#reading-and-writing-images).
Here it may only try the three allowed formats, so no other file parser ever runs on an upload.
"""

import struct
from io import BytesIO
from typing import ClassVar

from PIL import Image

from app.base.core.common.ports.file_inspector import FileInspector, FileRefusedError, InspectedFile

# What a damaged or disguised file makes Pillow raise while reading it. UnidentifiedImageError,
# for bytes that aren't one of the allowed formats, is an OSError.
_UNREADABLE = (OSError, SyntaxError, ValueError, EOFError, struct.error, Image.DecompressionBombError)


class PillowFileInspector(FileInspector):
    # The largest picture accepted: 33,177,600 pixels, an 8K image (Decision 13; Mastodon's
    # MAX_MATRIX_LIMIT, the idea only). Far under Pillow's own guard (MAX_IMAGE_PIXELS, about 89
    # million), so a "decompression bomb" is refused from its header, before any pixel is decoded.
    MAX_PIXELS: ClassVar[int] = 33_177_600

    # Pillow's format name -> the type and extension the file gets.
    IMAGE_TYPES: ClassVar[dict[str, tuple[str, str]]] = {
        "JPEG": ("image/jpeg", ".jpg"),
        "PNG": ("image/png", ".png"),
        "WEBP": ("image/webp", ".webp"),
    }

    # A PDF begins with these bytes. OWASP: a signature check "should not be used on its own"
    # (File Upload Cheat Sheet), so documents are also always sent as downloads (Decision 14).
    PDF_SIGNATURE: ClassVar[bytes] = b"%PDF-"

    IMAGE_REFUSED: ClassVar[str] = "Only JPEG, PNG and WebP images are accepted."
    DOCUMENT_REFUSED: ClassVar[str] = "Only PDF documents and JPEG, PNG and WebP images are accepted."

    def inspect_image(self, content: bytes) -> InspectedFile:
        try:
            # Opening reads only the header: the format and the size, no pixels yet.
            with Image.open(BytesIO(content), formats=list(self.IMAGE_TYPES)) as image:
                content_type, extension = self.IMAGE_TYPES[str(image.format)]
                width, height = image.size
                if width * height > self.MAX_PIXELS:
                    raise FileRefusedError(f"An image can have at most {self.MAX_PIXELS:,} pixels.")
                # Reads the rest of the file and checks it holds together, so a file that only
                # starts like an image is refused. It decodes nothing and changes nothing.
                image.verify()
        except _UNREADABLE as error:
            raise FileRefusedError(self.IMAGE_REFUSED) from error
        return InspectedFile(content_type=content_type, extension=extension, width=width, height=height)

    def inspect_document(self, content: bytes) -> InspectedFile:
        if content.startswith(self.PDF_SIGNATURE):
            return InspectedFile(content_type="application/pdf", extension=".pdf")
        try:
            return self.inspect_image(content)
        except FileRefusedError as error:
            # Too many pixels keeps its own message; anything else gets the documents' allow list.
            if str(error) == self.IMAGE_REFUSED:
                raise FileRefusedError(self.DOCUMENT_REFUSED) from error
            raise
