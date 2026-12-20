"""
The CLI login's limit per username (docs/plans/17-security.md, Step 1e; Decision 35).

The CLI has no login route: each run checks --username and --password in CliIdentityProvider.
RateLimitedCliIdentityProvider wraps it, as RateLimitedLogIn wraps the HTTP login (Decision 31):
every attempt is counted against the username before the password is checked, a username over its
limit is refused without a password check, and a successful login clears the username's count.
The CLI runs on the server itself, so it has no IP address and only the per-username limit applies.

Small limits keep the numbers easy to follow: 3 failed logins per username in a 15-minute window.
The real RateLimiter runs against the shared in-memory stubs, so these tests run the real counting
rules. CliIdentityProvider is stood in for by _RecordingCliIdentityProvider, which remembers how
often it was asked: that's how "a refused attempt never reaches the password check" is seen.
"""

import uuid
from dataclasses import replace
from datetime import timedelta

import pytest

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.services.rate_limiter import (
    LoginRateLimits,
    RateLimiter,
    RateLimitExceededError,
    RateLimitRule,
)
from app.base.main.cli.identity_provider import CliIdentityError, CliIdentityProvider, CliUsername
from app.base.main.cli.rate_limited_identity_provider import RateLimitedCliIdentityProvider
from app.base.outbound.exceptions import StorageError
from tests.base.unit.core.common.services.stubs import (
    InMemoryRateLimitStore,
    RateLimitStoreThatIsDown,
    StubRateLimitKeyHasher,
    StubUtcClock,
)

pytestmark = pytest.mark.story("SEC.D1.AT.J1.A1")

_WINDOW = timedelta(minutes=15)
# The same two rules the web app uses (RateLimitProvider builds one LoginRateLimits for both), so
# the CLI and the HTTP login share one count per username. The CLI only uses per_username.
_LIMITS = LoginRateLimits(
    per_username=RateLimitRule(name="login-per-username", limit=3, window=_WINDOW),
    per_ip=RateLimitRule(name="login-per-ip", limit=5, window=_WINDOW),
)
_USERNAME = CliUsername("peter-parker")
_USER_ID = UserId(uuid.uuid4())


class _RecordingCliIdentityProvider(CliIdentityProvider):
    """
    Stands in for CliIdentityProvider: `password_is_right` says whether the password typed is the
    account's, and every check that reaches it is counted. Its own dependencies (the database,
    bcrypt) are left out: the wrapper only ever calls get_current_user_id().
    """

    def __init__(self, *, password_is_right: bool) -> None:
        self.password_is_right = password_is_right
        self.checks = 0

    async def get_current_user_id(self) -> UserId:
        self.checks += 1
        if not self.password_is_right:
            raise CliIdentityError("Invalid username or password.")
        return _USER_ID


def _rate_limited(
    identity_provider: CliIdentityProvider, *, store: InMemoryRateLimitStore
) -> RateLimitedCliIdentityProvider:
    limiter = RateLimiter(store=store, clock=StubUtcClock(), hasher=StubRateLimitKeyHasher())
    return RateLimitedCliIdentityProvider(
        identity_provider=identity_provider, username=_USERNAME, rate_limiter=limiter, limits=_LIMITS
    )


async def test_past_the_username_limit_the_cli_login_is_refused_before_any_password_check() -> None:
    store = InMemoryRateLimitStore()
    wrong_password = _RecordingCliIdentityProvider(password_is_right=False)
    # 3 failures are let through to the password check, and each gets the usual error.
    for _ in range(3):
        with pytest.raises(CliIdentityError):
            await _rate_limited(wrong_password, store=store).get_current_user_id()

    # The 4th is refused with the HTTP login's own error and message, and never reaches the check.
    with pytest.raises(RateLimitExceededError) as refused:
        await _rate_limited(wrong_password, store=store).get_current_user_id()
    assert str(refused.value) == "Too many attempts. Please try again later."
    assert wrong_password.checks == 3


async def test_once_refused_even_the_right_password_isnt_checked() -> None:
    # The count is what decides, not the password: an attacker who guesses right after the limit
    # learns nothing, because the guess is never checked.
    store = InMemoryRateLimitStore()
    wrong_password = _RecordingCliIdentityProvider(password_is_right=False)
    for _ in range(3):
        with pytest.raises(CliIdentityError):
            await _rate_limited(wrong_password, store=store).get_current_user_id()
    right_password = _RecordingCliIdentityProvider(password_is_right=True)

    with pytest.raises(RateLimitExceededError):
        await _rate_limited(right_password, store=store).get_current_user_id()
    assert right_password.checks == 0


async def test_a_successful_cli_login_clears_the_usernames_count() -> None:
    # 2 failures, then the owner logs in: the count starts again, so 3 more failures are let
    # through to the password check before the next is refused (NIST SP 800-63B).
    store = InMemoryRateLimitStore()
    wrong_password = _RecordingCliIdentityProvider(password_is_right=False)
    for _ in range(2):
        with pytest.raises(CliIdentityError):
            await _rate_limited(wrong_password, store=store).get_current_user_id()

    right_password = _RecordingCliIdentityProvider(password_is_right=True)
    user_id = await _rate_limited(right_password, store=store).get_current_user_id()

    assert user_id == _USER_ID
    for _ in range(3):
        with pytest.raises(CliIdentityError):
            await _rate_limited(wrong_password, store=store).get_current_user_id()
    with pytest.raises(RateLimitExceededError):
        await _rate_limited(wrong_password, store=store).get_current_user_id()


async def test_when_the_store_is_down_the_cli_login_is_refused_without_a_password_check() -> None:
    # Fails closed, as the HTTP login does (503 there): with no counts, no guess is checked. The
    # CLI's error handler already prints any StorageError and exits with 1.
    right_password = _RecordingCliIdentityProvider(password_is_right=True)

    with pytest.raises(StorageError):
        await _rate_limited(right_password, store=RateLimitStoreThatIsDown()).get_current_user_id()
    assert right_password.checks == 0


async def test_switched_off_every_cli_login_reaches_the_password_check_and_nothing_is_counted() -> None:
    # RATE_LIMIT_LOGIN_ENABLED=false (docs/plans/17-security.md, Decision 55) switches off the
    # login limits wherever they apply, the CLI's included: the one LoginRateLimits carries it.
    store = InMemoryRateLimitStore()
    limiter = RateLimiter(store=store, clock=StubUtcClock(), hasher=StubRateLimitKeyHasher())
    wrong_password = _RecordingCliIdentityProvider(password_is_right=False)
    sut = RateLimitedCliIdentityProvider(
        identity_provider=wrong_password,
        username=_USERNAME,
        rate_limiter=limiter,
        limits=replace(_LIMITS, enabled=False),
    )

    # One more than the per-username limit of 3: each gets the usual wrong-password error.
    for _ in range(4):
        with pytest.raises(CliIdentityError):
            await sut.get_current_user_id()

    assert wrong_password.checks == 4
    assert store.counts == {}
