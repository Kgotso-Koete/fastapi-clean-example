from dataclasses import dataclass

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.visibility import Visibility


@dataclass(eq=False, kw_only=True)
class UserProfileVisibilityRow:
    """
    One account's choice of who may see its profile, as Postgres keeps it
    (docs/plans/18-public-profiles.md, Step 8; Decision 13): a row of user_profile_visibilities.

    Plain outbound record, not a core domain entity, like RateLimitBucket: the core's concept is
    Visibility, and this is only how the Postgres adapters keep it. Mapped so that map_tables, and
    with it Alembic, registers the table; the adapters themselves write and read the table directly.
    """

    user_id: UserId
    visibility: Visibility
