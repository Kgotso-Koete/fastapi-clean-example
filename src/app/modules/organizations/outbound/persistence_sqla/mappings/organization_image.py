from sqlalchemy import UUID, Column, DateTime, ForeignKey, Integer, Table
from sqlalchemy.orm import composite

from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.persistence_sqla.mappings.composite.stored_file import (
    stored_file_columns,
    stored_file_composite,
)
from app.base.outbound.persistence_sqla.registry import mapper_registry
from app.modules.organizations.core.common.entities.organization_image import OrganizationImage

# An organization's `images` field, stored as rows (docs/plans/12-file-storage.md, Step 8; Decisions
# 25 and 26): base's user_images twin. Never loaded on its own: the organizations mapping's `images`
# link loads an organization's rows with the organization.
organization_images_table = Table(
    "organization_images",
    mapper_registry.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    # Indexed: every organization load reads its images by this column. ON DELETE CASCADE removes
    # the rows with their organization (Decision 18); the files themselves go by Step 10's handler.
    Column(
        "organization_id",
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    ),
    # storage_key, filename, content_type, size_bytes, sha256, width, height: base's shared helper,
    # mappings/composite/stored_file.py.
    *stored_file_columns(),
    # The image's place in the list, 0, 1, 2… with no gaps, 0 being the logo (Decision 4); kept by
    # the organizations mapping's ordering_list.
    Column("position", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


def map_organization_images_table() -> None:
    mapper_registry.map_imperatively(
        OrganizationImage,
        organization_images_table,
        properties={
            "id_": organization_images_table.c.id,
            "stored_file": stored_file_composite(organization_images_table),
            "_created_at": composite(UtcDatetime, organization_images_table.c.created_at),
            # Set by the organizations mapping's ordering_list from the image's place in the list;
            # the domain never reads it, so it is underscored.
            "_position": organization_images_table.c.position,
        },
        column_prefix="__",
    )
