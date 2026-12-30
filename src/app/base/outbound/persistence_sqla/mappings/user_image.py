from sqlalchemy import UUID, Column, DateTime, ForeignKey, Integer, Table
from sqlalchemy.orm import composite

from app.base.core.common.entities.user_image import UserImage
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.persistence_sqla.mappings.composite.stored_file import (
    stored_file_columns,
    stored_file_composite,
)
from app.base.outbound.persistence_sqla.registry import mapper_registry

# A user's `images` field, stored as rows (docs/plans/12-file-storage.md, Step 7; Decisions 25 and
# 26). Never loaded on its own: the users mapping's `images` link loads a user's rows with the user.
user_images_table = Table(
    "user_images",
    mapper_registry.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    # Indexed: every user load reads its images by this column. ON DELETE CASCADE removes the rows
    # with their account (Decision 18); the files themselves are deleted by Step 10's handler.
    Column("user_id", UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    # storage_key, filename, content_type, size_bytes, sha256, width, height: see
    # mappings/composite/stored_file.py.
    *stored_file_columns(),
    # The image's place in the user's list, from 0, kept by the users mapping's ordering_list.
    Column("position", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


def map_user_images_table() -> None:
    mapper_registry.map_imperatively(
        UserImage,
        user_images_table,
        properties={
            "id_": user_images_table.c.id,
            "stored_file": stored_file_composite(user_images_table),
            "_created_at": composite(UtcDatetime, user_images_table.c.created_at),
            # Set by the users mapping's ordering_list from the image's place in the list; the
            # domain never reads it, so it is underscored.
            "_position": user_images_table.c.position,
        },
        column_prefix="__",
    )
