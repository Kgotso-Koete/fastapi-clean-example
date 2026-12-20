"""
Making and checking CSRF tokens (docs/plans/17-security.md, Step 2c; Decisions 6, 54 and 57;
SEC.D2.AT.J1.A2).

A token is `<random>.<signature>`: 32 random bytes, and an HMAC-SHA256 over that random value
together with what the token is tied to, the user's session (`session:<id>`) or `anonymous`
before login. This is OWASP's "signed double-submit cookie" (Cross-Site Request Forgery Prevention
Cheat Sheet): the server can tell its own tokens from anyone else's without storing them, because
only it knows the signing key, and a token made for one session is no use for another.

In plain terms: like a cloakroom ticket stamped with the venue's own stamp and the coat's number,
a ticket made at home (no stamp) or for another coat (another session) is turned away.

The signing key is derived from PasswordHasherSettings.PEPPER under its own label, `csrf-v1`, as
the API-key and rate-limit hashers derive theirs, so a value signed here can never match one made
for another feature.
"""

import hashlib
import hmac
import secrets
from typing import Final

# What a token made before login is tied to. After login it's `session:<id>`, so logging in makes
# the anonymous token useless and a fresh one is issued (login CSRF can't carry over).
ANONYMOUS: Final[str] = "anonymous"

_DOMAIN_SEPARATOR: Final[bytes] = b"csrf-v1"

# 32 random bytes: as many as a session id or an API key, far beyond guessing.
_RANDOM_BYTES: Final[int] = 32


class CsrfTokenSigner:
    def __init__(self, secret: bytes) -> None:
        # Derived once, not on every request.
        self._subkey = hmac.new(key=secret, msg=_DOMAIN_SEPARATOR, digestmod=hashlib.sha256).digest()

    def issue(self, binding: str) -> str:
        """A fresh token tied to `binding` (`session:<id>`, or ANONYMOUS before login)."""
        random_part = secrets.token_urlsafe(_RANDOM_BYTES)
        return f"{random_part}.{self._sign(random_part, binding)}"

    def is_valid(self, token: str, binding: str) -> bool:
        """Whether `token` was made by this server for `binding`. Never raises, whatever it's given."""
        parts = token.split(".")
        if len(parts) != 2 or not parts[0] or not parts[1]:
            return False
        random_part, signature = parts
        # A comparison that takes the same time however many characters match, so an attacker
        # can't work the signature out one character at a time from how long refusals take.
        return hmac.compare_digest(signature, self._sign(random_part, binding))

    def _sign(self, random_part: str, binding: str) -> str:
        # The binding comes first, with a separator neither part can contain ("!" is in neither a
        # base64url random value nor a session id), so two different pairs never sign the same text.
        message = f"{binding}!{random_part}".encode()
        return hmac.new(key=self._subkey, msg=message, digestmod=hashlib.sha256).hexdigest()
