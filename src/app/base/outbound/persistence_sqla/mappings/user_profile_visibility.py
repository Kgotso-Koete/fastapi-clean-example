from sqlalchemy import UUID, Column, Enum, ForeignKey, Table

from app.base.core.common.value_objects.visibility import Visibility
from app.base.outbound.adapters.user_profile_visibility_row import UserProfileVisibilityRow
from app.base.outbound.persistence_sqla.mappings.user import get_strenum_values
from app.base.outbound.persistence_sqla.registry import mapper_registry

# A person's choice of who may see their profile (docs/plans/18-public-profiles.md, Step 8;
# Decisions 4, 13 and 14), in a table of its own so that the original author's users table and User
# entity don't change: drop this table and its code, and the users are as they were. An account
# with no row is private.
user_profile_visibilities_table = Table(
    "user_profile_visibilities",
    mapper_registry.metadata,
    # One row per account at most, so the account's id is the key. ON DELETE CASCADE removes the row
    # with its account, however the account is deleted (Decision 14).
    Column("user_id", UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    # Stored the same way as users.role: a non-native enum holding the StrEnum's values.
    Column(
        "visibility",
        Enum(
            Visibility,
            name="user_profile_visibility",
            native_enum=False,
            validate_strings=True,
            values_callable=get_strenum_values,
        ),
        nullable=False,
    ),
)


def map_user_profile_visibilities_table() -> None:
    mapper_registry.map_imperatively(
        UserProfileVisibilityRow,
        user_profile_visibilities_table,
        properties={
            "user_id": user_profile_visibilities_table.c.user_id,
            "visibility": user_profile_visibilities_table.c.visibility,
        },
    )
