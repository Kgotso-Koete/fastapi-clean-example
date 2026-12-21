import hashlib
import hmac

from app.base.core.common.ports.one_time_token_hasher import OneTimeTokenHash, OneTimeTokenHasher
from app.base.core.common.value_objects.one_time_token import OneTimeToken

# Gives this hasher its own sub-key, derived from PasswordHasherSettings.PEPPER, as
# HmacSha256ApiKeyHasher does with "api-key-v1" and HmacSha256RateLimitKeyHasher with
# "rate-limit-v1" (docs/plans/17-security.md, Decision 26): a hash made here can never match one
# made for an API key or a rate-limit count, even for the same text.
_DOMAIN_SEPARATOR = b"one-time-token-v1"


class HmacSha256OneTimeTokenHasher(OneTimeTokenHasher):
    """
    HMAC-SHA256 over a one-time token (docs/plans/17-security.md, Step 4a; SEC.D4.US.J1.A1,
    SEC.D4.US.J2.A1).

    A fast hash is enough, unlike a password's bcrypt: the token is 256 random bits, so there's
    nothing to guess, as for API keys. Keyed with the pepper, so a copy of the database alone can't
    even check a token against a stored hash.
    """

    def __init__(self, pepper: bytes) -> None:
        # Derived once, not on every call.
        self._subkey = hmac.new(key=pepper, msg=_DOMAIN_SEPARATOR, digestmod=hashlib.sha256).digest()

    def hash(self, token: OneTimeToken) -> OneTimeTokenHash:
        digest = hmac.new(key=self._subkey, msg=token.value.encode(), digestmod=hashlib.sha256).hexdigest()
        return OneTimeTokenHash(digest)
