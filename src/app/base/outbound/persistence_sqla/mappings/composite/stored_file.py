"""
The seven columns every stored file has, and the composite that turns them into a StoredFile
(docs/plans/12-file-storage.md, Decision 25), shared by every table that holds files: a user's
documents here, then a user's and an organization's images, and an organization's documents.

The original author's nullable-composite recipe (mappings/composite/description.py), applied to a
value object with several columns: SQLAlchemy is given a factory instead of the StoredFile class,
because two of its fields are value objects of their own (StorageKey and StoredFileName) that the
columns' plain strings must be wrapped in, and `patch()` tells SQLAlchemy how to read the seven
plain values back out when saving.
"""

from typing import Any

from sqlalchemy import Column, Integer, String, Table
from sqlalchemy.orm import Composite, composite

from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName


def stored_file_columns() -> list[Column[Any]]:
    # New Column objects on every call: a column can belong to only one table. Column[Any]: the
    # list mixes text and number columns.
    return [
        # One row per file: a second row naming the same file would delete it from under the first.
        Column("storage_key", String, nullable=False, unique=True),
        Column("filename", String(StoredFileName.MAX_LEN), nullable=False),
        Column("content_type", String, nullable=False),
        Column("size_bytes", Integer, nullable=False),
        # SHA-256 written as hexadecimal is always 64 characters.
        Column("sha256", String(64), nullable=False),
        # An image's size in pixels; both NULL for a PDF.
        Column("width", Integer, nullable=True),
        Column("height", Integer, nullable=True),
    ]


def stored_file_from_columns(
    storage_key: str,
    filename: str,
    content_type: str,
    size_bytes: int,
    sha256: str,
    width: int | None,
    height: int | None,
) -> StoredFile:
    # The value objects check the loaded values again, so a row edited by hand into something
    # invalid fails loudly when loaded, instead of travelling on through the app.
    return StoredFile(
        storage_key=StorageKey(storage_key),
        filename=StoredFileName(filename),
        content_type=content_type,
        size_bytes=size_bytes,
        sha256=sha256,
        width=width,
        height=height,
    )


def stored_file_composite(table: Table) -> Composite[StoredFile]:
    # The table's seven file columns, in the order stored_file_from_columns takes them.
    c = table.c
    return composite(
        stored_file_from_columns,
        c.storage_key,
        c.filename,
        c.content_type,
        c.size_bytes,
        c.sha256,
        c.width,
        c.height,
    )


def patch() -> None:
    # Given a function instead of the class, SQLAlchemy can't read the values back out of a
    # StoredFile when saving; __composite_values__ tells it (one entry per column, in order). The
    # hasattr guard makes a second call harmless, as in description.py.
    if not hasattr(StoredFile, "__composite_values__"):
        setattr(  # noqa: B010
            StoredFile,
            "__composite_values__",
            lambda self: (
                self.storage_key.value,
                self.filename.value,
                self.content_type,
                self.size_bytes,
                self.sha256,
                self.width,
                self.height,
            ),
        )
