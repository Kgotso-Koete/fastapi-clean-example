"""
The abuse limits' rules (docs/plans/17-security.md, Steps 1b and 1c; Decisions 23 to 26).

Every test uses the same small limit, 3 attempts per 60 seconds, and a clock set by hand, so each
number below can be worked out on paper. Windows are aligned to the clock, so the minute
09:00:00-09:01:00 is one window and 09:01:00-09:02:00 the next.

How a count is worked out, for reading the numbers: this window's count (the new attempt
included), plus the previous window's count weighted by how much of it is still in view, rounded
down. At 09:01:15, 15 of the 60 seconds have passed, so 45/60 of the previous window still counts.
"""

from datetime import UTC, datetime, timedelta

import pytest

from app.base.core.common.services.rate_limiter import RateLimiter, RateLimitRule
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from tests.base.unit.core.common.services.stubs import (
    InMemoryRateLimitStore,
    StubRateLimitKeyHasher,
    StubUtcClock,
)

# The limiter is what every limit in D1 asks, so these tests prove part of each limit story.
pytestmark = [
    pytest.mark.story("SEC.D1.AT.J1.A1"),
    pytest.mark.story("SEC.D1.AT.J1.A2"),
    pytest.mark.story("SEC.D1.AT.J1.A3"),
    pytest.mark.story("SEC.D1.AT.J2.A1"),
    pytest.mark.story("SEC.D1.AT.J2.A4"),
]

_LOGIN = RateLimitRule(name="login-per-username", limit=3, window=timedelta(seconds=60))
_SIGN_UP = RateLimitRule(name="sign-up-per-ip", limit=3, window=timedelta(seconds=60))


def _at(hour: int, minute: int, second: int) -> UtcDatetime:
    """A moment on one fixed day, in UTC."""
    return UtcDatetime(datetime(2026, 1, 1, hour, minute, second, tzinfo=UTC))


# The clock, store and hasher stand-ins are shared with the tests of everything that asks the
# limiter, so they live in stubs.py beside StubPasswordHasher.


@pytest.fixture
def clock() -> StubUtcClock:
    return StubUtcClock()


@pytest.fixture
def store() -> InMemoryRateLimitStore:
    return InMemoryRateLimitStore()


@pytest.fixture
def limiter(store: InMemoryRateLimitStore, clock: StubUtcClock) -> RateLimiter:
    return RateLimiter(store=store, clock=clock, hasher=StubRateLimitKeyHasher())


async def _hit_times(limiter: RateLimiter, rule: RateLimitRule, key: str, times: int) -> list[bool]:
    """Makes `times` attempts and returns whether each one was allowed."""
    return [(await limiter.hit(rule, key)).allowed for _ in range(times)]


async def test_attempts_up_to_the_limit_are_allowed_and_the_next_is_refused(
    limiter: RateLimiter, clock: StubUtcClock
) -> None:
    clock.now = _at(9, 0, 10)

    assert await _hit_times(limiter, _LOGIN, "alice", 4) == [True, True, True, False]


async def test_a_refused_attempt_tells_the_caller_to_wait_the_whole_window(
    limiter: RateLimiter, clock: StubUtcClock
) -> None:
    # A fixed value, never a countdown that tells an attacker exactly when to try again.
    clock.now = _at(9, 0, 10)
    await _hit_times(limiter, _LOGIN, "alice", 3)

    decision = await limiter.hit(_LOGIN, "alice")

    assert decision.allowed is False
    assert decision.retry_after_seconds == 60


async def test_a_burst_at_the_end_of_one_window_still_counts_at_the_start_of_the_next(
    limiter: RateLimiter, clock: StubUtcClock
) -> None:
    # 3 attempts at 09:00:50, then the clock ticks into the next window. With fixed windows the
    # count would start again from 0 at 09:01:00, letting through 6 attempts in 16 seconds.
    clock.now = _at(9, 0, 50)
    await _hit_times(limiter, _LOGIN, "alice", 3)

    # At 09:01:06, 54/60 of the previous window is in view: 3 x 54/60 = 2.7, rounded down to 2.
    # The first attempt makes 2 + 1 = 3, at the limit; the second makes 2 + 2 = 4, over it.
    clock.now = _at(9, 1, 6)

    assert await _hit_times(limiter, _LOGIN, "alice", 2) == [True, False]


async def test_refused_attempts_count_too(limiter: RateLimiter, clock: StubUtcClock) -> None:
    # Decision 23. 6 attempts at 09:00:10: 3 allowed and 3 refused, and all 6 are counted.
    clock.now = _at(9, 0, 10)
    await _hit_times(limiter, _LOGIN, "alice", 6)

    # At 09:01:30, half the previous window is in view: 6 x 1/2 = 3, plus this attempt = 4, over
    # the limit. Had only the 3 allowed attempts been counted, it would be 3 x 1/2 = 1 + 1 = 2.
    clock.now = _at(9, 1, 30)

    assert await _hit_times(limiter, _LOGIN, "alice", 1) == [False]


async def test_a_caller_who_waits_gets_back_in(limiter: RateLimiter, clock: StubUtcClock) -> None:
    # Never locked out for good (SEC.D1.AT.J1.A1): once a whole window has passed with no
    # attempts, the old count is out of view.
    clock.now = _at(9, 0, 10)
    await _hit_times(limiter, _LOGIN, "alice", 6)

    clock.now = _at(9, 2, 30)

    assert await _hit_times(limiter, _LOGIN, "alice", 1) == [True]


async def test_clearing_a_count_starts_it_again_from_zero(limiter: RateLimiter, clock: StubUtcClock) -> None:
    # What a successful login does for its username.
    clock.now = _at(9, 0, 10)
    await _hit_times(limiter, _LOGIN, "alice", 4)

    await limiter.clear(_LOGIN, "alice")

    assert await _hit_times(limiter, _LOGIN, "alice", 3) == [True, True, True]


async def test_a_refund_gives_back_one_hit(limiter: RateLimiter, clock: StubUtcClock) -> None:
    # Decision 30: a successful login gives back its hit on the per-IP count, so that count holds
    # failures only, and an office's 50 people logging in at 9 am don't trip it. One hit back,
    # not the whole count: an attacker with one real account can't wipe their failures by
    # logging into it between guesses.
    clock.now = _at(9, 0, 10)
    await _hit_times(limiter, _LOGIN, "203.0.113.7", 3)

    await limiter.refund(_LOGIN, "203.0.113.7")

    # 3 - 1 = 2 counted, so one more attempt is allowed (3) and the next is over the limit (4).
    assert await _hit_times(limiter, _LOGIN, "203.0.113.7", 2) == [True, False]


async def test_a_refund_never_takes_a_count_below_zero(limiter: RateLimiter, clock: StubUtcClock) -> None:
    # A refund with nothing counted (say the login crossed into a new window while it ran) gives
    # back nothing, so it can never hand out extra attempts.
    clock.now = _at(9, 0, 10)
    await limiter.refund(_LOGIN, "203.0.113.7")

    assert await _hit_times(limiter, _LOGIN, "203.0.113.7", 4) == [True, True, True, False]


async def test_a_refund_is_hashed_like_every_other_key(
    limiter: RateLimiter, store: InMemoryRateLimitStore, clock: StubUtcClock
) -> None:
    # Decision 26: the refund reaches the same hashed key the hit was counted under.
    clock.now = _at(9, 0, 10)
    await limiter.hit(_LOGIN, "alice")

    await limiter.refund(_LOGIN, "alice")

    assert store.counts == {(StubRateLimitKeyHasher().hash("login-per-username:alice"), _at(9, 0, 0).value): 0}


async def test_each_caller_has_their_own_count(limiter: RateLimiter, clock: StubUtcClock) -> None:
    clock.now = _at(9, 0, 10)
    await _hit_times(limiter, _LOGIN, "alice", 4)

    assert await _hit_times(limiter, _LOGIN, "bob", 1) == [True]


async def test_each_rule_has_its_own_count_for_the_same_caller(limiter: RateLimiter, clock: StubUtcClock) -> None:
    # The same text, counted under two rules: being over the login limit says nothing about
    # sign-ups.
    clock.now = _at(9, 0, 10)
    await _hit_times(limiter, _LOGIN, "203.0.113.7", 4)

    assert await _hit_times(limiter, _SIGN_UP, "203.0.113.7", 1) == [True]


async def test_the_store_only_ever_sees_a_hash_of_who_is_counted(
    limiter: RateLimiter, store: InMemoryRateLimitStore, clock: StubUtcClock
) -> None:
    # Decision 26: the Postgres table and Redis hold no usernames or IP addresses. The rule's
    # name and the caller are hashed together, so even which rule a count belongs to is hidden.
    clock.now = _at(9, 0, 10)
    await limiter.hit(_LOGIN, "alice")

    stored_keys = {key for key, _ in store.counts}

    assert stored_keys == {StubRateLimitKeyHasher().hash("login-per-username:alice")}


async def test_clearing_one_rule_leaves_the_other_rules_count_alone(limiter: RateLimiter, clock: StubUtcClock) -> None:
    clock.now = _at(9, 0, 10)
    await _hit_times(limiter, _LOGIN, "203.0.113.7", 4)
    await _hit_times(limiter, _SIGN_UP, "203.0.113.7", 4)

    await limiter.clear(_LOGIN, "203.0.113.7")

    assert await _hit_times(limiter, _SIGN_UP, "203.0.113.7", 1) == [False]
