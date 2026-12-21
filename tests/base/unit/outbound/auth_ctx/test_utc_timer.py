"""
The session timer's rules (docs/plans/17-security.md, Step 2b; Decision 53; SEC.D2.AT.J1.A6).

A login session has two limits:
- **Idle** (SESSION_TTL_MIN, 5 minutes by default, the original author's): a session nobody uses
  for 5 minutes ends. Each use near the end of those 5 minutes pushes the end forward, so an
  active user isn't logged out in the middle of their work.
- **Absolute** (SESSION_ABSOLUTE_TTL_MIN, 8 hours by default): however often it's used, a
  session ends 8 hours after its login.

SEC.D2.AT.J1.A6, an abuse case: an attacker who has stolen a session cookie wants to keep it alive
for ever by using it every few minutes, so that they keep acting as the user long after they stole
it. With the idle limit alone, every use pushes the end forward, so the session never ends. The
absolute limit stops that: 8 hours after the login, the stolen cookie is worthless, however busy
the attacker has kept it. OWASP's Session Management cheat sheet asks for both limits.

The session row stores when it started, `created_at`, and the deadline is worked out from the
setting (Decision 53), so lowering the setting, say after a break-in, ends long-running sessions
at once too.
"""

import uuid
from datetime import timedelta

import pytest

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.auth_ctx.model import AuthSession, SessionId
from app.base.outbound.auth_ctx.utc_timer import AuthSessionUtcTimer

pytestmark = pytest.mark.story("SEC.D2.AT.J1.A6")

_IDLE_TTL = timedelta(minutes=5)
_ABSOLUTE_TTL = timedelta(hours=8)
# A session is refreshed in the last fifth of its idle time: the last minute of 5.
_REFRESH_THRESHOLD_RATIO = 0.2

# How far apart two readings of the clock may be within one test.
_CLOCK_TOLERANCE = timedelta(seconds=5)


def _timer(absolute_ttl: timedelta | None = _ABSOLUTE_TTL) -> AuthSessionUtcTimer:
    return AuthSessionUtcTimer(
        ttl=_IDLE_TTL,
        refresh_threshold_ratio=_REFRESH_THRESHOLD_RATIO,
        absolute_ttl=absolute_ttl,
    )


def _session(timer: AuthSessionUtcTimer, *, started_ago: timedelta, idle_expiry_in: timedelta) -> AuthSession:
    """A session that logged in `started_ago`, and whose idle limit ends `idle_expiry_in` from now."""
    now = timer.now.value
    return AuthSession(
        id_=SessionId("session-1"),
        user_id=UserId(uuid.uuid4()),
        created_at=UtcDatetime(now - started_ago),
        expiration=UtcDatetime(now + idle_expiry_in),
    )


def test_a_session_within_both_limits_isnt_expired() -> None:
    timer = _timer()
    session = _session(timer, started_ago=timedelta(hours=1), idle_expiry_in=timedelta(minutes=4))

    assert not timer.is_expired(session)


def test_a_session_used_all_along_ends_at_its_absolute_lifetime() -> None:
    # Used a minute ago, so its idle limit is 4 minutes away, but it logged in just over 8 hours
    # ago: the stolen cookie that was kept busy is no longer accepted.
    timer = _timer()
    session = _session(
        timer,
        started_ago=_ABSOLUTE_TTL + timedelta(seconds=1),
        idle_expiry_in=timedelta(minutes=4),
    )

    assert timer.is_expired(session)


# The idle limit is also the original rule a user relies on to stay logged in while
# active (docs/plans/user-stories/account-user-stories.md).
@pytest.mark.story("USR.D1.US.J2.A2")
def test_a_session_left_idle_still_ends_at_its_idle_limit() -> None:
    # The original author's rule stays: logged in an hour ago, unused for over 5 minutes.
    timer = _timer()
    session = _session(timer, started_ago=timedelta(hours=1), idle_expiry_in=-timedelta(seconds=1))

    assert timer.is_expired(session)


@pytest.mark.story("USR.D1.US.J2.A2")
def test_a_refresh_far_from_the_deadline_gives_a_full_idle_period() -> None:
    # Logged in an hour ago, in its last minute of idle time: a use now gives it another 5 minutes,
    # as before.
    timer = _timer()
    session = _session(timer, started_ago=timedelta(hours=1), idle_expiry_in=timedelta(seconds=30))

    assert timer.needs_refresh(session)
    refreshed = timer.refreshed_expiration(session)
    assert abs(refreshed.value - (timer.now.value + _IDLE_TTL)) < _CLOCK_TOLERANCE


def test_a_refresh_near_the_deadline_never_goes_past_it() -> None:
    # Logged in 7 hours 59 minutes ago, in its last minute of idle time: a use now can extend it
    # only to the 8-hour mark, one minute away, never 5 more minutes.
    timer = _timer()
    session = _session(
        timer,
        started_ago=_ABSOLUTE_TTL - timedelta(minutes=1),
        idle_expiry_in=timedelta(seconds=30),
    )

    refreshed = timer.refreshed_expiration(session)

    assert refreshed.value == session.created_at.value + _ABSOLUTE_TTL


def test_a_session_already_at_its_deadline_isnt_refreshed_again() -> None:
    # Its idle limit already ends at the 8-hour mark: refreshing would change nothing, and would
    # write the same row on every request in its last minute.
    timer = _timer()
    now = timer.now.value
    created_at = now - _ABSOLUTE_TTL + timedelta(seconds=30)
    session = AuthSession(
        id_=SessionId("session-1"),
        user_id=UserId(uuid.uuid4()),
        created_at=UtcDatetime(created_at),
        expiration=UtcDatetime(created_at + _ABSOLUTE_TTL),
    )

    assert not timer.needs_refresh(session)


# SESSION_ABSOLUTE_TTL_ENABLED=false (docs/plans/17-security.md, Decision 55): the timer gets no
# absolute lifetime, and a session has only its idle limit, as before Step 2b.


def test_switched_off_a_session_used_all_along_never_reaches_a_deadline() -> None:
    # Logged in 9 hours ago, past the 8 hours it would otherwise have, and used a minute ago.
    timer = _timer(absolute_ttl=None)
    session = _session(timer, started_ago=timedelta(hours=9), idle_expiry_in=timedelta(minutes=4))

    assert not timer.is_expired(session)


def test_switched_off_a_refresh_always_gives_a_full_idle_period() -> None:
    # Logged in 9 hours ago, in its last minute of idle time: a use now gives it another 5 minutes.
    timer = _timer(absolute_ttl=None)
    session = _session(timer, started_ago=timedelta(hours=9), idle_expiry_in=timedelta(seconds=30))

    assert timer.needs_refresh(session)
    refreshed = timer.refreshed_expiration(session)
    assert abs(refreshed.value - (timer.now.value + _IDLE_TTL)) < _CLOCK_TOLERANCE


def test_switched_off_a_session_left_idle_still_ends_at_its_idle_limit() -> None:
    timer = _timer(absolute_ttl=None)
    session = _session(timer, started_ago=timedelta(hours=1), idle_expiry_in=-timedelta(seconds=1))

    assert timer.is_expired(session)
