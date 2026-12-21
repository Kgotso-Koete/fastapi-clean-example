from abc import abstractmethod
from typing import NewType, Protocol

from app.base.core.common.value_objects.one_time_token import OneTimeToken

# What the database keeps instead of the token (64 hexadecimal characters).
OneTimeTokenHash = NewType("OneTimeTokenHash", str)


class OneTimeTokenHasher(Protocol):
    """
    Port for storing a one-time token only as a keyed hash (docs/plans/17-security.md, Step 4a;
    SEC.D4.US.J1.A1, SEC.D4.US.J2.A1).

    A password-reset or email-verification link carries the token; the database holds only its
    hash, so a copy of the database contains no link that works. Deterministic, so the token a link
    brings back finds its stored hash.
    """

    @abstractmethod
    def hash(self, token: OneTimeToken) -> OneTimeTokenHash: ...
