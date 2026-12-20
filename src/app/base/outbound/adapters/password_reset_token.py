from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(eq=False, kw_only=True)
class PasswordResetToken:
    """
    One account's live password-reset token, as the Postgres store keeps it
    (docs/plans/17-security.md, Step 4b; SEC.D4.US.J1.A1).

    token_hash is the token's keyed hash (OneTimeTokenHasher), never the token: a copy of the table
    holds no link that works. user_id is the table's primary key, so an account has at most one
    live token, and a new request replaces it. expires_at is when the link stops working.

    Plain outbound record, not a core domain entity, like RateLimitBucket beside it: the core's
    concepts are OneTimeToken and the PasswordResetTokenStore port, and this is only how the
    Postgres store keeps a token. The store reads and writes the table directly; the class exists so
    the table is mapped like every other one, and `make migration` sees it.
    """

    user_id: UUID
    token_hash: str
    expires_at: datetime
