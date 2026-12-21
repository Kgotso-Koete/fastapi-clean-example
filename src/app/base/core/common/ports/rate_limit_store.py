from abc import abstractmethod
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

from app.base.core.common.value_objects.utc_datetime import UtcDatetime


@dataclass(frozen=True, slots=True)
class WindowCounts:
    """How many hits a key has in the current window (this one included) and in the one before."""

    current: int
    previous: int


class RateLimitStore(Protocol):
    """
    Port for storing the abuse-limit counts (docs/plans/17-security.md, D1; Decision 24).

    Like nginx's `limit_req_zone`, which is only the shared memory holding the counts, a store
    only stores: it never decides whether a caller is over a limit. That's RateLimiter's job
    (core/common/services/rate_limiter.py), so the rules live in one place and every store
    behaves the same. Postgres is the default store and Redis the optional one; each implements
    just these two methods.
    """

    @abstractmethod
    async def add_hit(self, *, key: str, window_start: UtcDatetime, window: timedelta) -> WindowCounts:
        """
        Adds one hit to `key`'s count for the window starting at `window_start`, and returns that
        window's count (this hit included) and the previous window's (`window_start - window`).
        The add and the read happen as one atomic step, so two requests at the same moment can't
        both read the same count.
        """

    @abstractmethod
    async def remove_hit(self, *, key: str, window_start: UtcDatetime) -> None:
        """
        Takes one hit back off `key`'s count for the window starting at `window_start` (a
        successful login gives back its hit on the per-IP count, Decision 30). Never below zero:
        a window with no hits is left as it is, so a refund can never hand out extra attempts.
        """

    @abstractmethod
    async def clear(self, *, key: str) -> None:
        """Forgets every count `key` has, as if it had never been seen (a successful login does this)."""
