from sqlalchemy import UUID, Column, DateTime, ForeignKey, Table
from sqlalchemy.orm import composite

from app.base.core.common.entities.user_document import UserDocument
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.persistence_sqla.mappings.composite.stored_file import (
    stored_file_columns,
    stored_file_composite,
)
from app.base.outbound.persistence_sqla.registry import mapper_registry

# A user's private documents (docs/plans/12-file-storage.md, Step 6; Decision 26): its own table,
# pointed at by the user's id, never loaded with the user.
user_documents_table = Table(
    "user_documents",
    mapper_registry.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    # Indexed: every read and the upload's count look a user's documents up by this column. ON
    # DELETE CASCADE removes the rows with their account (Decision 18); the files themselves are
    # deleted by Step 10's handler.
    Column("user_id", UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    # storage_key, filename, content_type, size_bytes, sha256, width, height: see
    # mappings/composite/stored_file.py.
    *stored_file_columns(),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


def map_user_documents_table() -> None:
    mapper_registry.map_imperatively(
        UserDocument,
        user_documents_table,
        properties={
            "id_": user_documents_table.c.id,
            "user_id": user_documents_table.c.user_id,
            "stored_file": stored_file_composite(user_documents_table),
            "_created_at": composite(UtcDatetime, user_documents_table.c.created_at),
        },
        column_prefix="__",
    )
