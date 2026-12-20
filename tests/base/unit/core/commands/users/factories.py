from app.base.core.commands.ports.password_reset_token_store import PasswordResetTokenStore
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.ports.one_time_token_hasher import OneTimeTokenHash, OneTimeTokenHasher
from app.base.core.common.value_objects.one_time_token import OneTimeToken
from app.base.core.common.value_objects.utc_datetime import UtcDatetime

# Shared fakes for the two password-reset commands' unit tests (docs/plans/17-security.md, Step 4b):
# RequestPasswordReset stores a token, ResetPassword uses it up, and both tests need the same store.


class FakeOneTimeTokenHasher(OneTimeTokenHasher):
    """Tags the token instead of hashing it, so a test can see the store got something other than
    the token itself, without depending on the real algorithm (tested in
    test_hmac_sha256_one_time_token_hasher.py)."""

    def hash(self, token: OneTimeToken) -> OneTimeTokenHash:
        return OneTimeTokenHash(f"hashed:{token.value}")


class FakePasswordResetTokenStore(PasswordResetTokenStore):
    """
    The reset tokens kept in a dict, by hash, following the port's rules: one live token per
    account, and a token used up by its first successful use. Each call is logged in `calls`, when
    given, so a test can check the order against commits and events.
    """

    def __init__(self, calls: list[str] | None = None) -> None:
        self._calls = calls if calls is not None else []
        self.tokens: dict[OneTimeTokenHash, tuple[UserId, UtcDatetime]] = {}

    async def replace(self, *, user_id: UserId, token_hash: OneTimeTokenHash, expires_at: UtcDatetime) -> None:
        self._calls.append("replace")
        # The account's older token, if any, stops working.
        self.tokens = {key: value for key, value in self.tokens.items() if value[0] != user_id}
        self.tokens[token_hash] = (user_id, expires_at)

    async def consume(self, *, token_hash: OneTimeTokenHash, now: UtcDatetime) -> UserId | None:
        self._calls.append("consume")
        stored = self.tokens.get(token_hash)
        if stored is None:
            return None
        user_id, expires_at = stored
        # Used up whether or not it was still in time, as the real store's one DELETE does.
        del self.tokens[token_hash]
        return user_id if now.value < expires_at.value else None
