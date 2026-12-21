import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.base.core.common.entities.types_ import UserPasswordHash
from app.base.core.common.ports.password_hasher import PasswordHasher
from app.base.core.common.ports.rate_limit_store import WindowCounts
from app.base.core.common.value_objects.raw_password import RawPassword
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.exceptions import StorageError


class StubPasswordHasher(PasswordHasher):
    async def hash(self, raw_password: RawPassword) -> UserPasswordHash:
        return UserPasswordHash(hashlib.sha256(raw_password.value).digest())

    async def verify(self, raw_password: RawPassword, hashed_password: UserPasswordHash) -> bool:
        return await self.hash(raw_password) == hashed_password


class CountingPasswordHasher(StubPasswordHasher):
    """
    StubPasswordHasher that counts the password work asked of it, for the login timing tests
    (docs/plans/17-security.md, Step 3c; SEC.D3.AT.J1.A3). The real hasher is bcrypt, slow on
    purpose, so each hash or verify is what a login's time is made of: a login that does the same
    number of them whether or not the username exists takes about as long either way. Counting is
    exact, where timing a test run would be flaky.
    """

    def __init__(self) -> None:
        self.operations = 0

    async def hash(self, raw_password: RawPassword) -> UserPasswordHash:
        self.operations += 1
        return await super().hash(raw_password)

    async def verify(self, raw_password: RawPassword, hashed_password: UserPasswordHash) -> bool:
        # The parent's verify calls hash; count this one call, not that one too.
        self.operations += 1
        return UserPasswordHash(hashlib.sha256(raw_password.value).digest()) == hashed_password


# The abuse limits' stand-ins (docs/plans/17-security.md, D1), shared by the RateLimiter tests and
# by the tests of everything that asks it, such as RateLimitedLogIn.


@dataclass
class StubUtcClock:
    """A clock the test sets by hand (UtcClock's shape). Starts at 09:00 on a fixed day, UTC."""

    now: UtcDatetime = field(default_factory=lambda: UtcDatetime(datetime(2026, 1, 1, 9, 0, tzinfo=UTC)))


class StubRateLimitKeyHasher:
    """
    RateLimitKeyHasher's shape. A plain SHA-256 is enough here: the tests only need a hash that is
    the same for the same text and hides it; the real, keyed hasher has its own tests.
    """

    def hash(self, key: str) -> str:
        return hashlib.sha256(key.encode()).hexdigest()


@dataclass
class InMemoryRateLimitStore:
    """
    RateLimitStore kept in a dict, so unit tests need no database. It only stores, like the real
    stores; every rule is RateLimiter's own code, so the tests run the real rules.
    """

    counts: dict[tuple[str, datetime], int] = field(default_factory=dict)

    async def add_hit(self, *, key: str, window_start: UtcDatetime, window: timedelta) -> WindowCounts:
        bucket = (key, window_start.value)
        self.counts[bucket] = self.counts.get(bucket, 0) + 1
        previous = self.counts.get((key, window_start.value - window), 0)
        return WindowCounts(current=self.counts[bucket], previous=previous)

    async def remove_hit(self, *, key: str, window_start: UtcDatetime) -> None:
        bucket = (key, window_start.value)
        # Never below zero, and nothing to take back from a window with no hits.
        if self.counts.get(bucket, 0) > 0:
            self.counts[bucket] -= 1

    async def clear(self, *, key: str) -> None:
        for bucket in [bucket for bucket in self.counts if bucket[0] == key]:
            del self.counts[bucket]


class RateLimitStoreThatIsDown(InMemoryRateLimitStore):
    """
    A store whose database can't be reached, as SqlaRateLimitStore reports it (StorageError), for
    the tests of what each limit does without its count: the login and sign-up limits fail closed
    (nothing behind them runs), the request limits fail open (the request gets through).
    """

    async def add_hit(self, *, key: str, window_start: UtcDatetime, window: timedelta) -> WindowCounts:
        raise StorageError
