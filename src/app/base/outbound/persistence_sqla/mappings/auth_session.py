from sqlalchemy import UUID, Column, DateTime, ForeignKey, String, Table, func
from sqlalchemy.orm import composite

from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.auth_ctx.model import AuthSession
from app.base.outbound.persistence_sqla.registry import mapper_registry

auth_sessions_table = Table(
    "auth_sessions",
    mapper_registry.metadata,
    Column("id", String, primary_key=True),
    Column(
        "user_id",
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("expiration", DateTime(timezone=True), nullable=False),
    # When the user logged in (docs/plans/17-security.md, Step 2b; Decision 53). The database's own
    # now() is the default only for rows that existed before this column: they get the moment the
    # migration ran as their start. The app always sets it at login.
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)


def map_auth_sessions_table() -> None:
    mapper_registry.map_imperatively(
        AuthSession,
        auth_sessions_table,
        properties={
            "id_": auth_sessions_table.c.id,
            "user_id": auth_sessions_table.c.user_id,
            "expiration": composite(UtcDatetime, auth_sessions_table.c.expiration),
            "created_at": composite(UtcDatetime, auth_sessions_table.c.created_at),
        },
        column_prefix="__",
    )
