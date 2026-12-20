from datetime import UTC, datetime, timedelta

from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.auth_ctx.model import AuthSession


class AuthSessionUtcTimer:
    """
    A login session's two limits (the absolute one added in docs/plans/17-security.md, Step 2b;
    Decision 53; SEC.D2.AT.J1.A6):
    - idle (`ttl`): a session nobody uses for `ttl` ends; a use in the last part of it
      (`refresh_threshold_ratio`) pushes the end forward, so an active user isn't logged out
      mid-use.
    - absolute (`absolute_ttl`): however often it's used, a session ends `absolute_ttl` after its
      login (`created_at`). Without it, a stolen cookie kept busy would never stop working.
      None when SESSION_ABSOLUTE_TTL_ENABLED=false (Decision 55): then a session has no deadline,
      only the idle limit, as before Step 2b.
    """

    def __init__(
        self,
        ttl: timedelta,
        refresh_threshold_ratio: float,
        absolute_ttl: timedelta | None,
    ) -> None:
        self._ttl = ttl
        self._refresh_threshold_ratio = refresh_threshold_ratio
        self._absolute_ttl = absolute_ttl

    @property
    def now(self) -> UtcDatetime:
        return UtcDatetime(datetime.now(UTC))

    @property
    def expiration_from_now(self) -> UtcDatetime:
        return UtcDatetime(self.now.value + self._ttl)

    def is_expired(self, session: AuthSession) -> bool:
        # Past its idle limit, or past its absolute deadline, whichever comes first.
        now = self.now
        deadline = self._deadline(session)
        return session.expiration <= now or (deadline is not None and deadline <= now)

    def needs_refresh(self, session: AuthSession) -> bool:
        # A session whose idle limit already ends at its deadline can't be extended any further, so
        # it isn't refreshed again: that would write the same row on every request in its last
        # minutes.
        deadline = self._deadline(session)
        if deadline is not None and session.expiration >= deadline:
            return False
        remaining = session.expiration.value - self.now.value
        return remaining <= self._ttl * self._refresh_threshold_ratio

    def refreshed_expiration(self, session: AuthSession) -> UtcDatetime:
        """A full idle period from now, but never past the session's absolute deadline."""
        deadline = self._deadline(session)
        if deadline is None:
            return self.expiration_from_now
        return min(self.expiration_from_now, deadline)

    def _deadline(self, session: AuthSession) -> UtcDatetime | None:
        """
        When the session ends however often it's used: `absolute_ttl` after its login. None when
        the absolute lifetime is switched off.
        """
        if self._absolute_ttl is None:
            return None
        return UtcDatetime(session.created_at.value + self._absolute_ttl)
