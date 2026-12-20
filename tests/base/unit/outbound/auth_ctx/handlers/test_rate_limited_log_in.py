"""
The login limits around the original LogIn (docs/plans/17-security.md, Step 1d; Decisions 30 to 32).

RateLimitedLogIn counts every attempt against the username typed and the caller's IP address
before the original LogIn runs, refuses once either count is over its limit, and on a successful
login clears the username's count and gives back its own hit on the IP address's count, so both
counts end up holding failed logins only.

Small limits keep the numbers easy to follow: 3 failed logins per username and 5 per IP address,
in a 15-minute window. The real RateLimiter runs against the shared in-memory stubs, so these
tests run the real counting rules. The original LogIn is stood in for by _RecordingLogIn, which
remembers every attempt that reached it: that's how "a refused attempt never reaches the password
check" is seen.
"""

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app.base.core.common.services.rate_limiter import (
    LoginRateLimits,
    RateLimiter,
    RateLimitExceededError,
    RateLimitRule,
)
from app.base.core.queries.models.user import UserQm
from app.base.outbound.auth_ctx.exceptions import AuthenticationError
from app.base.outbound.auth_ctx.handlers.log_in import LogIn, LogInRequest
from app.base.outbound.auth_ctx.handlers.rate_limited_log_in import RateLimitedLogIn
from tests.base.unit.core.common.services.stubs import (
    InMemoryRateLimitStore,
    StubRateLimitKeyHasher,
    StubUtcClock,
)

_WINDOW = timedelta(minutes=15)
_LIMITS = LoginRateLimits(
    per_username=RateLimitRule(name="login-per-username", limit=3, window=_WINDOW),
    per_ip=RateLimitRule(name="login-per-ip", limit=5, window=_WINDOW),
)
_RIGHT_PASSWORD = "Right-Password-1"
_WRONG_PASSWORD = "Wrong-Password-1"

_USER = UserQm(
    id=uuid.uuid4(),
    username="alice1",
    email="alice@example.com",
    phone_number="27821234567",
    role="user",
    is_active=True,
    created_at=datetime(2026, 1, 1, tzinfo=UTC),
    updated_at=datetime(2026, 1, 1, tzinfo=UTC),
    description=None,
)


class _RecordingLogIn(LogIn):
    """
    Stands in for the original LogIn: every account's password is _RIGHT_PASSWORD, and every
    attempt that reaches it is remembered. Its own dependencies (the database, bcrypt, sessions)
    are left out: the wrapper only ever calls execute().
    """

    def __init__(self) -> None:
        self.attempts: list[LogInRequest] = []

    async def execute(self, request: LogInRequest) -> UserQm:
        self.attempts.append(request)
        if request.password != _RIGHT_PASSWORD:
            raise AuthenticationError
        return _USER


@pytest.fixture
def log_in() -> _RecordingLogIn:
    return _RecordingLogIn()


@pytest.fixture
def sut(log_in: _RecordingLogIn) -> RateLimitedLogIn:
    limiter = RateLimiter(store=InMemoryRateLimitStore(), clock=StubUtcClock(), hasher=StubRateLimitKeyHasher())
    return RateLimitedLogIn(log_in=log_in, rate_limiter=limiter, limits=_LIMITS)


async def _fail(sut: RateLimitedLogIn, identifier: str, client_ip: str) -> None:
    """One failed login, which the original LogIn refuses with its usual 401 error."""
    with pytest.raises(AuthenticationError):
        await sut.execute(LogInRequest(identifier=identifier, password=_WRONG_PASSWORD), client_ip=client_ip)


@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
async def test_a_login_under_both_limits_reaches_log_in_and_returns_its_answer(
    sut: RateLimitedLogIn, log_in: _RecordingLogIn
) -> None:
    request = LogInRequest(identifier="alice1", password=_RIGHT_PASSWORD)

    user = await sut.execute(request, client_ip="203.0.113.7")

    assert user == _USER
    assert log_in.attempts == [request]


@pytest.mark.story("SEC.D1.AT.J1.A1")
async def test_past_the_username_limit_an_attempt_is_refused_before_any_password_check(
    sut: RateLimitedLogIn, log_in: _RecordingLogIn
) -> None:
    # 3 failures for alice1, each from a different address so only the username's count fills.
    for last_part in (1, 2, 3):
        await _fail(sut, "alice1", f"203.0.113.{last_part}")

    # The 4th attempt is refused even with the right password, and never reaches LogIn, so no
    # password is checked: a refused guess costs no bcrypt and can't confirm a right password.
    with pytest.raises(RateLimitExceededError) as refused:
        await sut.execute(LogInRequest(identifier="alice1", password=_RIGHT_PASSWORD), client_ip="203.0.113.4")

    assert len(log_in.attempts) == 3
    # Wait the whole window, a fixed value: never a countdown that tells an attacker when to retry.
    assert refused.value.retry_after_seconds == 900


@pytest.mark.story("SEC.D1.AT.J1.A2")
async def test_past_the_ip_limit_attempts_are_refused_whatever_the_username(
    sut: RateLimitedLogIn, log_in: _RecordingLogIn
) -> None:
    # One common password tried against many usernames from one address: 5 failures, each for a
    # different username, so only the address's count fills.
    for number in range(1, 6):
        await _fail(sut, f"user{number}x", "203.0.113.7")

    with pytest.raises(RateLimitExceededError):
        await sut.execute(LogInRequest(identifier="user6x", password=_WRONG_PASSWORD), client_ip="203.0.113.7")

    assert len(log_in.attempts) == 5


@pytest.mark.story("SEC.D1.AT.J1.A1")
async def test_a_successful_login_clears_the_usernames_count(sut: RateLimitedLogIn) -> None:
    # 2 failures, then the owner logs in: their count starts again from zero (NIST SP 800-63B).
    await _fail(sut, "alice1", "203.0.113.1")
    await _fail(sut, "alice1", "203.0.113.2")
    await sut.execute(LogInRequest(identifier="alice1", password=_RIGHT_PASSWORD), client_ip="203.0.113.3")

    # So 3 more failures are allowed (each reaches LogIn and gets its 401), and only the next is
    # refused. Without the clear, the 2 earlier failures would have refused the 2nd of these.
    for last_part in (4, 5, 6):
        await _fail(sut, "alice1", f"203.0.113.{last_part}")
    with pytest.raises(RateLimitExceededError):
        await sut.execute(LogInRequest(identifier="alice1", password=_WRONG_PASSWORD), client_ip="203.0.113.7")


@pytest.mark.story("SEC.D1.AT.J1.A2")
async def test_a_successful_login_gives_back_only_its_own_hit_on_the_ip_count(sut: RateLimitedLogIn) -> None:
    # Decision 30. 4 failures from one address, then bob logs in from it: his one hit comes back,
    # so the address still holds its 4 failures (not 0, which would let an attacker with one real
    # account wipe their guesses), and an office's successful logins never add up.
    for number in range(1, 5):
        await _fail(sut, f"user{number}x", "203.0.113.7")
    await sut.execute(LogInRequest(identifier="bob11", password=_RIGHT_PASSWORD), client_ip="203.0.113.7")

    # 4 + 1 = 5 is still within the limit; the next one, 6, is over it.
    await _fail(sut, "user5x", "203.0.113.7")
    with pytest.raises(RateLimitExceededError):
        await sut.execute(LogInRequest(identifier="user6x", password=_WRONG_PASSWORD), client_ip="203.0.113.7")


@pytest.mark.story("SEC.D1.AT.J1.A1")
async def test_an_email_counts_once_however_it_is_typed(sut: RateLimitedLogIn) -> None:
    # Decision 32: the count is keyed on what was typed, tidied the way LogIn tidies it. An email
    # is trimmed and lowercased, so these three spellings are one count.
    await _fail(sut, "Alice@Example.com", "203.0.113.1")
    await _fail(sut, " alice@example.com", "203.0.113.2")
    await _fail(sut, "ALICE@EXAMPLE.COM ", "203.0.113.3")

    with pytest.raises(RateLimitExceededError):
        await sut.execute(
            LogInRequest(identifier="alice@example.com", password=_RIGHT_PASSWORD), client_ip="203.0.113.4"
        )


@pytest.mark.story("SEC.D1.AT.J1.A1")
async def test_a_username_is_counted_exactly_as_typed(sut: RateLimitedLogIn, log_in: _RecordingLogIn) -> None:
    # A username is matched exactly by LogIn ("Alice1" and "alice1" are different accounts), so
    # it's counted exactly too: filling one doesn't touch the other.
    for last_part in (1, 2, 3):
        await _fail(sut, "Alice1", f"203.0.113.{last_part}")

    await _fail(sut, "alice1", "203.0.113.4")

    assert log_in.attempts[-1].identifier == "alice1"


@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
async def test_switched_off_every_login_reaches_log_in_and_nothing_is_counted(log_in: _RecordingLogIn) -> None:
    # RATE_LIMIT_LOGIN_ENABLED=false (docs/plans/17-security.md, Decision 55), to compare a
    # frontend's behaviour with and without the limits on a laptop: the login is the original one,
    # with nothing counted, so switching back on starts from clean counts.
    store = InMemoryRateLimitStore()
    limiter = RateLimiter(store=store, clock=StubUtcClock(), hasher=StubRateLimitKeyHasher())
    sut = RateLimitedLogIn(log_in=log_in, rate_limiter=limiter, limits=replace(_LIMITS, enabled=False))

    # One more than the per-username limit of 3: each wrong password still gets LogIn's own 401.
    for _ in range(4):
        await _fail(sut, "alice1", "203.0.113.7")
    user = await sut.execute(LogInRequest(identifier="alice1", password=_RIGHT_PASSWORD), client_ip="203.0.113.7")

    assert user == _USER
    assert len(log_in.attempts) == 5
    assert store.counts == {}
