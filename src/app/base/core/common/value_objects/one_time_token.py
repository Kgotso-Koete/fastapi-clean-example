import re
import secrets
from dataclasses import dataclass, field
from typing import ClassVar, Self

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.base import ValueObject


@dataclass(frozen=True, slots=True, repr=False)
class OneTimeToken(ValueObject):
    """
    The random token a password-reset or email-verification link carries (docs/plans/17-security.md,
    Step 4a; SEC.D4.US.J1.A1, SEC.D4.US.J2.A1).

    It works like a password for one use: whoever holds the link can reset the password or confirm
    the email. So it's 256 bits from the operating system's secure random source (`secrets`), the
    size the API keys use, which nobody can guess, and it's stored only as a keyed hash
    (OneTimeTokenHasher). A token a client sends back is checked for its shape before anything
    looks it up, and its value is never shown when the object is printed, in a log line or a
    traceback (`repr=False`).
    """

    # 32 random bytes in URL-safe base64 without padding: 43 letters, digits, "-" and "_", which a
    # link carries without escaping.
    RANDOM_BYTES: ClassVar[int] = 32
    PATTERN: ClassVar[re.Pattern[str]] = re.compile(r"[A-Za-z0-9_-]{43}")

    value: str = field(repr=False)

    def __post_init__(self) -> None:
        # One message for every wrong shape: the link was mistyped or cut short, and saying more
        # would help nobody but someone probing the route.
        if not self.PATTERN.fullmatch(self.value):
            raise BusinessTypeError("This link is invalid or has expired.")

    @classmethod
    def generate(cls) -> Self:
        """A fresh token, for a new link."""
        return cls(secrets.token_urlsafe(cls.RANDOM_BYTES))
