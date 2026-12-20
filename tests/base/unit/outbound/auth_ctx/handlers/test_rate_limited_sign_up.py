"""
The sign-up limit around the original SignUp (docs/plans/17-security.md, Step 1f; Decisions 31, 30
and 36).

RateLimitedSignUp counts every attempt against the caller's IP address before the original SignUp
runs, and refuses once the count is over its limit. Unlike login, nothing is ever given back: a
script that creates accounts succeeds every time, so counting only failures would never stop it
(Decision 30). A sign-up that fails with "username taken" counts too, because it still told the
caller that the username exists (SEC.D3.T5).

In nginx terms: a `limit_req zone=signup` on the one `location /api/v1/account/signup/`.

A small limit keeps the numbers easy to follow: 3 sign-ups per IP address in a 1-hour window. The
real RateLimiter runs against the shared in-memory stubs, so these tests run the real counting
rules. The original SignUp is stood in for by _RecordingSignUp, which remembers every attempt that
reached it: that's how "a refused attempt never reaches SignUp" is seen.
"""

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app.base.core.commands.exceptions import UsernameAlreadyExistsError
from app.base.core.common.services.rate_limiter import RateLimiter, RateLimitExceededError, RateLimitRule
from app.base.core.queries.models.user import UserQm
from app.base.outbound.auth_ctx.handlers.rate_limited_sign_up import RateLimitedSignUp, SignUpRateLimits
from app.base.outbound.auth_ctx.handlers.sign_up import SignUp, SignUpRequest
from app.base.outbound.exceptions import StorageError
from tests.base.unit.core.common.services.stubs import (
    InMemoryRateLimitStore,
    RateLimitStoreThatIsDown,
    StubRateLimitKeyHasher,
    StubUtcClock,
)

pytestmark = pytest.mark.story("SEC.D1.AT.J1.A3")

_LIMITS = SignUpRateLimits(per_ip=RateLimitRule(name="signup-per-ip", limit=3, window=timedelta(hours=1)))
_CALLER = "203.0.113.7"
_TAKEN_USERNAME = "taken-name"


def _request(username: str) -> SignUpRequest:
    return SignUpRequest(
        username=username, password="Right-Password-1", email=f"{username}@example.com", phone_number="0821000016"
    )


def _user(username: str) -> UserQm:
    return UserQm(
        id=uuid.uuid4(),
        username=username,
        email=f"{username}@example.com",
        phone_number="27821000016",
        role="user",
        is_active=True,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        updated_at=datetime(2026, 1, 1, tzinfo=UTC),
        description=None,
    )


class _RecordingSignUp(SignUp):
    """
    Stands in for the original SignUp: every username but _TAKEN_USERNAME is free, and every
    attempt that reaches it is remembered. Its own dependencies (the database, bcrypt, events) are
    left out: the wrapper only ever calls execute().
    """

    def __init__(self) -> None:
        self.attempts: list[SignUpRequest] = []

    async def execute(self, request: SignUpRequest) -> UserQm:
        self.attempts.append(request)
        if request.username == _TAKEN_USERNAME:
            raise UsernameAlreadyExistsError
        return _user(request.username)


@pytest.fixture
def sign_up() -> _RecordingSignUp:
    return _RecordingSignUp()


def _rate_limited(sign_up: SignUp, *, store: InMemoryRateLimitStore | None = None) -> RateLimitedSignUp:
    limiter = RateLimiter(
        store=store or InMemoryRateLimitStore(), clock=StubUtcClock(), hasher=StubRateLimitKeyHasher()
    )
    return RateLimitedSignUp(sign_up=sign_up, rate_limiter=limiter, limits=_LIMITS)


async def test_a_sign_up_under_the_limit_reaches_sign_up_and_returns_its_answer(sign_up: _RecordingSignUp) -> None:
    request = _request("new-person1")

    user = await _rate_limited(sign_up).execute(request, client_ip=_CALLER)

    assert user.username == "new-person1"
    assert sign_up.attempts == [request]


async def test_past_the_limit_a_sign_up_is_refused_before_sign_up_runs(sign_up: _RecordingSignUp) -> None:
    sut = _rate_limited(sign_up)
    # 3 sign-ups from one address all succeed: nothing is given back for a success, so the 3 hits
    # stay counted. Counting only failures would never stop a script whose sign-ups all work.
    for number in (1, 2, 3):
        await sut.execute(_request(f"new-person{number}"), client_ip=_CALLER)

    # The 4th is refused and never reaches SignUp: no password is hashed and no row is written.
    with pytest.raises(RateLimitExceededError) as refused:
        await sut.execute(_request("new-person4"), client_ip=_CALLER)

    assert len(sign_up.attempts) == 3
    # Wait the whole 1-hour window, a fixed value: never a countdown that tells a script when to
    # start again.
    assert refused.value.retry_after_seconds == 3600


async def test_a_sign_up_refused_as_taken_still_counts(sign_up: _RecordingSignUp) -> None:
    # "Username taken" told the caller that the account exists (SEC.D3.T5), so checking usernames
    # one by one through sign-up is limited too: 3 "taken" answers, then the 4th attempt, even for a
    # free username, is refused.
    sut = _rate_limited(sign_up)
    for _ in range(3):
        with pytest.raises(UsernameAlreadyExistsError):
            await sut.execute(_request(_TAKEN_USERNAME), client_ip=_CALLER)

    with pytest.raises(RateLimitExceededError):
        await sut.execute(_request("new-person1"), client_ip=_CALLER)

    assert len(sign_up.attempts) == 3


async def test_each_ip_address_has_its_own_count(sign_up: _RecordingSignUp) -> None:
    # One address filling its count doesn't stop another: the limit is per caller.
    sut = _rate_limited(sign_up)
    for number in (1, 2, 3):
        await sut.execute(_request(f"new-person{number}"), client_ip=_CALLER)

    user = await sut.execute(_request("someone-else"), client_ip="198.51.100.9")

    assert user.username == "someone-else"


async def test_when_the_store_is_down_sign_up_is_refused_without_running(sign_up: _RecordingSignUp) -> None:
    # Decision 36: sign-up fails closed, as login does. With no count, a script can't be told
    # apart from a person, so nobody signs up until the store is back. The sign-up route already
    # answers StorageError with 503 ("try again later").
    sut = _rate_limited(sign_up, store=RateLimitStoreThatIsDown())

    with pytest.raises(StorageError):
        await sut.execute(_request("new-person1"), client_ip=_CALLER)

    assert sign_up.attempts == []


async def test_switched_off_every_sign_up_reaches_sign_up_and_nothing_is_counted(sign_up: _RecordingSignUp) -> None:
    # RATE_LIMIT_SIGNUP_ENABLED=false (docs/plans/17-security.md, Decision 55): sign-up is the
    # original one, with nothing counted.
    store = InMemoryRateLimitStore()
    limiter = RateLimiter(store=store, clock=StubUtcClock(), hasher=StubRateLimitKeyHasher())
    sut = RateLimitedSignUp(sign_up=sign_up, rate_limiter=limiter, limits=replace(_LIMITS, enabled=False))

    # One more than the limit of 3 from one address.
    for number in (1, 2, 3, 4):
        await sut.execute(_request(f"new-person{number}"), client_ip=_CALLER)

    assert len(sign_up.attempts) == 4
    assert store.counts == {}
