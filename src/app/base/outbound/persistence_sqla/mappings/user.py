from enum import StrEnum

from sqlalchemy import UUID, Boolean, Column, DateTime, Enum, LargeBinary, String, Table
from sqlalchemy.ext.orderinglist import ordering_list
from sqlalchemy.orm import composite, relationship

from app.base.core.common.entities.types_ import UserRole
from app.base.core.common.entities.user import User
from app.base.core.common.entities.user_image import UserImage
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.phone_number import PhoneNumber
from app.base.core.common.value_objects.username import Username
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.persistence_sqla.mappings.composite.description import nullable_description
from app.base.outbound.persistence_sqla.mappings.user_image import user_images_table
from app.base.outbound.persistence_sqla.registry import mapper_registry


def get_strenum_values(enum_cls: type[StrEnum]) -> list[str]:
    """Return member values instead of member names for SQLAlchemy Enum storage."""
    return [e.value for e in enum_cls]


users_table = Table(
    "users",
    mapper_registry.metadata,
    Column("id", UUID(as_uuid=True), primary_key=True),
    Column("username", String(Username.MAX_LEN), nullable=False, unique=True),
    Column("email", String(Email.MAX_LEN), nullable=False, unique=True),
    Column("phone_number", String(PhoneNumber.MAX_LEN), nullable=False, unique=True),
    Column("password_hash", LargeBinary, nullable=False),
    Column(
        "role",
        Enum(
            UserRole,
            name="user_role",
            native_enum=False,
            validate_strings=True,
            values_callable=get_strenum_values,
        ),
        nullable=False,
    ),
    Column("is_active", Boolean, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    # Optional (docs/plans/10-profile-editing.md, decision 1): NULL = no
    # description. Its length is Description's rule, not the column's.
    Column("description", String, nullable=True),
)


def map_users_table() -> None:
    mapper_registry.map_imperatively(
        User,
        users_table,
        properties={
            "id_": users_table.c.id,
            "username": composite(Username, users_table.c.username),
            "email": composite(Email, users_table.c.email),
            "phone_number": composite(PhoneNumber, users_table.c.phone_number),
            "password_hash": users_table.c.password_hash,
            "role": users_table.c.role,
            "is_active": users_table.c.is_active,
            "_created_at": composite(UtcDatetime, users_table.c.created_at),
            "updated_at": composite(UtcDatetime, users_table.c.updated_at),
            # A factory instead of the Description class, so NULL loads as
            # None; see mappings/composite/description.py.
            "description": composite(nullable_description, users_table.c.description),
            # The user's images, the rows of user_images in position order
            # (docs/plans/12-file-storage.md, Decision 26; the exception in AGENTS.md
            # Clause 10.2). Loaded with every user in one extra query (select-in loading), the
            # cost Decision 26 accepted; ordering_list writes each image's place in the
            # list into its position; an image taken out of the list loses its row
            # (delete-orphan); a deleted account's rows go by the database's ON DELETE
            # CASCADE (passive_deletes).
            "images": relationship(
                UserImage,
                order_by=user_images_table.c.position,
                collection_class=ordering_list("_position"),
                lazy="selectin",
                cascade="all, delete-orphan",
                passive_deletes=True,
            ),
        },
        column_prefix="__",
    )
