import hashlib
import hmac

from app.base.core.common.ports.rate_limit_key_hasher import RateLimitKeyHasher

# Gives this hasher its own sub-key, derived from PasswordHasherSettings.PEPPER, as
# HmacSha256ApiKeyHasher does with "api-key-v1": each feature that uses the pepper gets different
# secret bytes, so a hash made here can never match one made for API keys, even for the same text.
_DOMAIN_SEPARATOR = b"rate-limit-v1"


class HmacSha256RateLimitKeyHasher(RateLimitKeyHasher):
    """
    Deterministic HMAC-SHA256 over a rate-limit key (docs/plans/17-security.md, Decision 26).

    Deterministic, because the same caller must land on the same count every time. Keyed, not a
    plain SHA-256, because there are only about 4 billion IPv4 addresses: anyone with a copy of
    the counts could hash them all in minutes and read off who was counted. With the pepper mixed
    in, they'd need the app's secret too.

    Changing the pepper simply starts every count again from zero, which is harmless: counts only
    last a window or two.
    """

    def __init__(self, pepper: bytes) -> None:
        # Derived once, not on every call: hash() runs on every counted request.
        self._subkey = hmac.new(key=pepper, msg=_DOMAIN_SEPARATOR, digestmod=hashlib.sha256).digest()

    def hash(self, key: str) -> str:
        return hmac.new(key=self._subkey, msg=key.encode(), digestmod=hashlib.sha256).hexdigest()
