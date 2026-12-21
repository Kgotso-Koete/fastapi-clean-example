from abc import abstractmethod
from typing import Protocol


class RateLimitKeyHasher(Protocol):
    """
    Port for hiding who a rate-limit count belongs to (docs/plans/17-security.md, D1; Decision 26).

    RateLimiter hashes every key ("login-per-username:alice", "sign-up-per-ip:203.0.113.7") before
    it reaches a store, so the Postgres table and Redis hold no usernames or IP addresses, only
    hashes that can't be turned back without the app's secret.
    """

    @abstractmethod
    def hash(self, key: str) -> str: ...
