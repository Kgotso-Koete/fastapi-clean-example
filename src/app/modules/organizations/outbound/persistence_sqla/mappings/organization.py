from sqlalchemy import UUID, Column, DateTime, ForeignKey, String, Table
from sqlalchemy.ext.orderinglist import ordering_list
from sqlalchemy.orm import composite, relationship

from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.persistence_sqla.registry import mapper_registry
from app.modules.organizations.core.common.entities.organization import Organization
from app.modules.organizations.core.common.entities.organization_image import OrganizationImage
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_image import (
    organization_images_table,
)

organizations_table = Table(
    "organizations",
    mapper_registry.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("name", String, nullable=False),
    # Mandatory, like name: every organization explains itself. Length and
    # allowed characters are Description's rules, not the column's.
    Column("description", String, nullable=False),
    # No ondelete: deleting a user must not silently take their
    # organization (and every other member's access to it) with them.
    # SET NULL since docs/plans/17-security.md, Step 5a (SEC.D5.US.J1.A3): the organization still
    # stays, and only the deleted creator's id is cleared, so an account can be deleted at all.
    Column(
        "created_by_user_id",
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    ),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


def map_organizations_table() -> None:
    mapper_registry.map_imperatively(
        Organization,
        organizations_table,
        properties={
            "id_": organizations_table.c.id,
            # Wrapped in the value object on load and unwrapped on write, the
            # same way users.username maps to Username.
            "name": composite(OrganizationName, organizations_table.c.name),
            # Non-nullable, so composite() is safe -- the same as name.
            "description": composite(Description, organizations_table.c.description),
            "created_by_user_id": organizations_table.c.created_by_user_id,
            # Non-nullable, so composite() is safe here -- same as
            # ApiKey.created_at.
            "_created_at": composite(UtcDatetime, organizations_table.c.created_at),
            # The organization's images, the rows of organization_images in position order
            # (docs/plans/12-file-storage.md, Decision 26), as base's users mapping loads a user's.
            # Loaded with every organization in one extra query (select-in loading); ordering_list writes each
            # image's place in the list into its position, so a reorder or a deleted logo renumbers
            # the rest; an image taken out of the list loses its row (delete-orphan); a deleted
            # organization's rows go by the database's ON DELETE CASCADE (passive_deletes).
            # reorder_on_append: reorder_images gives the organization a new list, and SQLAlchemy
            # appends the images it already had to it; without this, ordering_list keeps each one's
            # old position, and the new order is never saved. A load appends in position order, so
            # it changes nothing.
            "images": relationship(
                OrganizationImage,
                order_by=organization_images_table.c.position,
                collection_class=ordering_list("_position", reorder_on_append=True),
                lazy="selectin",
                cascade="all, delete-orphan",
                passive_deletes=True,
            ),
        },
        column_prefix="__",
    )
