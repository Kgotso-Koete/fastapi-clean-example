from abc import abstractmethod
from typing import Protocol

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.ports.one_time_token_hasher import OneTimeTokenHash
from app.base.core.common.value_objects.utc_datetime import UtcDatetime


class PasswordResetTokenStore(Protocol):
    """
    Port for the password-reset tokens waiting to be used (docs/plans/17-security.md, Step 4b;
    SEC.D4.US.J1.A1). Transactional: commit required.

    It keeps only each token's keyed hash (OneTimeTokenHasher), never the token, so a copy of this
    table holds no link that works. One account has at most one live token: asking again replaces
    the last one, so an older email's link stops working.
    """

    @abstractmethod
    async def replace(self, *, user_id: UserId, token_hash: OneTimeTokenHash, expires_at: UtcDatetime) -> None:
        """Keeps this hash as the account's only reset token, valid until `expires_at`."""
        ...

    @abstractmethod
    async def consume(self, *, token_hash: OneTimeTokenHash, now: UtcDatetime) -> UserId | None:
        """
        Uses the token up: removes it in one step, so two requests racing with the same link can't
        both succeed, and returns its account. Returns None when no token has this hash, or when
        it has expired by `now` (at `expires_at` exactly, it has).
        """
        ...
