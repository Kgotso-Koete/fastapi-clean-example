from sqlalchemy import UUID, Column, DateTime, ForeignKey, Table
from sqlalchemy.orm import composite

from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.persistence_sqla.mappings.composite.stored_file import (
    stored_file_columns,
    stored_file_composite,
)
from app.base.outbound.persistence_sqla.registry import mapper_registry
from app.modules.organizations.core.common.entities.organization_document import OrganizationDocument

# An organization's documents (docs/plans/12-file-storage.md, Step 9; Decisions 25 and 26): base's
# user_documents twin, plus who uploaded each. Its own table, pointed at by the organization's id,
# never loaded with the organization.
organization_documents_table = Table(
    "organization_documents",
    mapper_registry.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    # Indexed: every read and the upload's count look an organization's documents up by this
    # column. ON DELETE CASCADE removes the rows with their organization (Decision 18); the files
    # themselves are deleted by Step 10's handler.
    Column(
        "organization_id",
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    # Who uploaded it. ON DELETE SET NULL, like organizations.created_by_user_id: the document is
    # the organization's, so it stays when its uploader's account is deleted (FIL.D6.SY.J1.A1).
    Column("uploaded_by_user_id", UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    # storage_key, filename, content_type, size_bytes, sha256, width, height: base's shared helper,
    # mappings/composite/stored_file.py.
    *stored_file_columns(),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


def map_organization_documents_table() -> None:
    mapper_registry.map_imperatively(
        OrganizationDocument,
        organization_documents_table,
        properties={
            "id_": organization_documents_table.c.id,
            "organization_id": organization_documents_table.c.organization_id,
            "uploaded_by_user_id": organization_documents_table.c.uploaded_by_user_id,
            "stored_file": stored_file_composite(organization_documents_table),
            "_created_at": composite(UtcDatetime, organization_documents_table.c.created_at),
        },
        column_prefix="__",
    )
