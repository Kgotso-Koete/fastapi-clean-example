"""
The abuse limits' rules (docs/plans/17-security.md, D1; Decisions 23 to 26).

Like an nginx `limit_req` rule reading its zone's counts, RateLimiter reads the counts a
RateLimitStore keeps and decides whether a caller is over a limit. The login, sign-up and request
limits all ask it, so the rules live in this one place, and the Postgres and Redis stores only
store.

How a limit is counted, in plain terms:
- **Every attempt counts, refused ones too** (Decision 23, as django-ratelimit and
  express-rate-limit do). A script that keeps going after its 429 keeps itself blocked, and its
  count shows that it kept going.
- **Windows are aligned to the clock.** A 15-minute window runs 09:00-09:15, then 09:15-09:30,
  so every server agrees which window a moment falls in.
- **A sliding window, not a fixed one.** With fixed windows, someone could send a full limit at
  09:14:59 and another at 09:15:00: twice the limit in one second. So the previous window still
  counts, weighted by how much of it is still in view: at 09:18:45 a quarter of the 15 minutes has
  passed, so three quarters of the previous window's count is added to this one's, rounded down.
  This is what OWASP prefers over fixed windows, computed as the `limits` library does.
- **Stores only see hashes** (Decision 26). Who is counted (a username, an IP address) is hashed
  here, with the app's secret mixed in, before any store sees it, so the Postgres table and Redis
  hold no personal information.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import ClassVar

from app.base.core.common.exceptions import BaseError, BusinessTypeError
from app.base.core.common.ports.rate_limit_key_hasher import RateLimitKeyHasher
from app.base.core.common.ports.rate_limit_store import RateLimitStore
from app.base.core.common.ports.utc_clock import UtcClock
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.utc_datetime import UtcDatetime

# Windows are counted from this moment, so a window of any length starts at the same instants on
# every server: 60-second windows at every whole minute, 15-minute ones at :00, :15, :30 and :45.
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class RateLimitRule:
    """
    One limit, such as "login per username: 10 per 15 minutes". `name` keeps each rule's counts
    apart, so a username counted for logins and the same text counted for sign-ups never share a
    count.
    """

    name: str
    limit: int
    window: timedelta


@dataclass(frozen=True, slots=True)
class LoginRateLimits:
    """
    The two login limits, built from RateLimitSettings when the app starts: failed logins per
    username (SEC.D1.AT.J1.A1) and per IP address (SEC.D1.AT.J1.A2). Kept apart, as OWASP's
    Credential Stuffing Prevention sheet asks: one guarding an account, the other a source.

    Shared by every way in that checks a password: the HTTP login, the CLI login and the public
    API's route that issues an API key (docs/plans/17-security.md, Decisions 35 and 61). They all
    count under these same rules, so a guess through any of them uses up the same tries. Here in
    core, beside the rules' own RateLimitRule, so each of them can import it (Decision 62).
    """

    per_username: RateLimitRule
    per_ip: RateLimitRule
    # RATE_LIMIT_LOGIN_ENABLED (docs/plans/17-security.md, Decision 55). Off, every login goes
    # straight to the code behind it and nothing is counted, wherever the limits apply.
    enabled: bool = True


def login_count_key(identifier: str) -> str:
    """
    What the per-username login count is keyed on (Decision 32): what was typed, tidied the way
    the login tidies it, without looking anything up. An email address is trimmed and lowercased
    (the Email value object), so "Alice@Example.com " and "alice@example.com" are one count;
    anything else is a username, which the login matches exactly, so it's counted exactly.

    One function for every way in that checks a password (Decision 62), so the same account lands
    on the same count from the HTTP login and from the API-key route.
    """
    try:
        return Email(identifier).value
    except BusinessTypeError:
        return identifier


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    """
    Whether this attempt may go ahead, and how long to tell a refused caller to wait.
    `retry_after_seconds` is always the whole window, a fixed value: never a countdown, which
    would tell an attacker exactly when to try again (OWASP Authentication Cheat Sheet).
    """

    allowed: bool
    retry_after_seconds: int


class RateLimitExceededError(BaseError):
    """
    A caller is over one of the abuse limits; the HTTP layer answers 429 Too Many Requests.

    The message is fixed and says nothing about which limit was hit or how many attempts are
    left, and `retry_after_seconds` is the whole window, never a countdown (OWASP Authentication
    and Bot Management cheat sheets): an attacker learns nothing that helps them pace their next
    try. It's raised by whatever enforces a limit (the login limits, later sign-up and the request
    limits), so every limit answers the same way.
    """

    default_message: ClassVar[str] = "Too many attempts. Please try again later."

    def __init__(self, *, retry_after_seconds: int) -> None:
        super().__init__()
        self.retry_after_seconds = retry_after_seconds


class RateLimiter:
    def __init__(self, store: RateLimitStore, clock: UtcClock, hasher: RateLimitKeyHasher) -> None:
        self._store = store
        self._clock = clock
        self._hasher = hasher

    async def hit(self, rule: RateLimitRule, key: str) -> RateLimitDecision:
        """Counts one attempt by `key` under `rule`, and says whether it may go ahead."""
        now = self._clock.now.value
        window_start = self._window_start(now, rule)

        # The attempt is counted first, whatever the answer (Decision 23).
        counts = await self._store.add_hit(
            key=self._store_key(rule, key),
            window_start=UtcDatetime(window_start),
            window=rule.window,
        )

        # How much of the previous window is still in view: all of it at the start of this
        # window, none of it at the end. Worked out in whole microseconds (timedelta // timedelta),
        # so the result is exact and rounded down.
        still_in_view = rule.window - (now - window_start)
        weighted_count = counts.previous * still_in_view // rule.window + counts.current

        return RateLimitDecision(
            allowed=weighted_count <= rule.limit,
            retry_after_seconds=int(rule.window.total_seconds()),
        )

    async def refund(self, rule: RateLimitRule, key: str) -> None:
        """
        Gives back one hit `key` made under `rule` in the current window (Decision 30).

        A successful login refunds its hit on the per-IP count, so that count holds failures
        only: an office whose 50 people share one IP address isn't limited at 9 am just for
        logging in. Only one hit comes back, never the whole count, so an attacker with one real
        account can't wipe their failed guesses by logging into it in between. This is
        express-rate-limit's skipSuccessfulRequests. Each limit chooses whether to use it: the
        sign-up limit never does, because every sign-up attempt counts (SEC.D1.AT.J1.A3).
        """
        window_start = self._window_start(self._clock.now.value, rule)
        await self._store.remove_hit(key=self._store_key(rule, key), window_start=UtcDatetime(window_start))

    async def clear(self, rule: RateLimitRule, key: str) -> None:
        """Forgets `key`'s count under `rule` (a successful login clears its username's count)."""
        await self._store.clear(key=self._store_key(rule, key))

    @staticmethod
    def _window_start(now: datetime, rule: RateLimitRule) -> datetime:
        """Which window `now` falls in: how many whole windows have passed since _EPOCH."""
        return _EPOCH + ((now - _EPOCH) // rule.window) * rule.window

    def _store_key(self, rule: RateLimitRule, key: str) -> str:
        """
        The rule's name in front of the caller's key, so each rule keeps its own count, then
        hashed (Decision 26), so the store never sees who is counted or under which rule.
        """
        return self._hasher.hash(f"{rule.name}:{key}")
