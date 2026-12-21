from abc import abstractmethod
from dataclasses import dataclass
from typing import Protocol

from app.base.core.common.value_objects.utc_datetime import UtcDatetime


@dataclass(frozen=True, slots=True, kw_only=True)
class PurgeCounts:
    """How many rows a purge deleted, of each kind."""

    sessions: int
    rate_limit_counts: int


class ExpiredDataPurger(Protocol):
    """
    Deletes data whose time is up (docs/plans/17-security.md, Step 5f; SEC.D5.SY.J1.A1):
    login sessions that have ended, and rate-limit counts whose window is over. Each row carries
    its own expiry, so no period needs a setting. Transactional: commit required.
    """

    @abstractmethod
    async def purge(self, *, now: UtcDatetime) -> PurgeCounts: ...
