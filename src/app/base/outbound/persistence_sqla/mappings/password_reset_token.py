from sqlalchemy import UUID, Column, DateTime, ForeignKey, String, Table

from app.base.outbound.adapters.password_reset_token import PasswordResetToken
from app.base.outbound.persistence_sqla.registry import mapper_registry

password_reset_tokens_table = Table(
    "password_reset_tokens",
    mapper_registry.metadata,
    # One live token per account: the account is the key, so a new request replaces the old row.
    # Deleted with its account (ON DELETE CASCADE), as API keys and sessions are.
    Column("user_id", UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    # The token's keyed SHA-256 hex digest (OneTimeTokenHasher): always 64 characters. Unique and
    # indexed, because a link coming back is looked up by it.
    Column("token_hash", String(64), nullable=False, unique=True, index=True),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)


def map_password_reset_tokens_table() -> None:
    mapper_registry.map_imperatively(
        PasswordResetToken,
        password_reset_tokens_table,
        properties={
            "user_id": password_reset_tokens_table.c.user_id,
            "token_hash": password_reset_tokens_table.c.token_hash,
            "expires_at": password_reset_tokens_table.c.expires_at,
        },
        column_prefix="__",
    )
