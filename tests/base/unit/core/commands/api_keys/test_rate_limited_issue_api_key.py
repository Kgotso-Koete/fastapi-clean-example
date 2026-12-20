"""
The login limits around IssueApiKey (docs/plans/17-security.md, Decisions 61 and 62).

Issuing an API key checks a username or email address and a password, so it's a login in all but
name: without the login limits, an attacker could guess one account's password far faster through
`POST /public/v1/api-keys/` than through the login. RateLimitedIssueApiKey puts the same limits in
front of it, in the same way RateLimitedLogIn does for the HTTP login, under the same rules: every
attempt is counted against the username typed and the caller's IP address, an attempt over either
limit is refused before any password is checked, and a successful one clears the username's count
and gives back its own hit on the address's count.

SEC.D1.AT.J1.A1, an abuse case: an attacker wants to try thousands of passwords against one
username, so that they take over that account. SEC.D1.AT.J1.A2: thousands of usernames with common
passwords from one address. Both are stopped here as at the login, and because the rules are the
same, a guess through either door uses up the same tries.

Small limits keep the numbers easy to follow, as in RateLimitedLogIn's tests: 3 failures per
username and 5 per IP address, in a 15-minute window. The real RateLimiter runs against the shared
in-memory stubs. IssueApiKey is stood in for by _RecordingIssueApiKey, which remembers every attempt
that reached it.
"""

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app.base.core.commands.api_key_exceptions import InvalidApiKeyCredentialsError
from app.base.core.commands.issue_api_key import IssueApiKey, IssueApiKeyRequest, IssueApiKeyResponse
from app.base.core.commands.rate_limited_issue_api_key import RateLimitedIssueApiKey
from app.base.core.common.services.rate_limiter import (
    LoginRateLimits,
    RateLimiter,
    RateLimitExceededError,
    RateLimitRule,
)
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

_ISSUED = IssueApiKeyResponse(
    id=uuid.uuid4(),
    raw_key="ak_issued-for-the-tests",
    label=None,
    created_at=datetime(2026, 1, 1, tzinfo=UTC),
    expires_at=datetime(2026, 1, 31, tzinfo=UTC),
)


class _RecordingIssueApiKey(IssueApiKey):
    """
    Stands in for IssueApiKey: every account's password is _RIGHT_PASSWORD, and every attempt that
    reaches it is remembered. Its own dependencies (the database, bcrypt) are left out: the wrapper
    only ever calls execute().
    """

    def __init__(self) -> None:
        self.attempts: list[IssueApiKeyRequest] = []

    async def execute(self, request: IssueApiKeyRequest) -> IssueApiKeyResponse:
        self.attempts.append(request)
        if request.password != _RIGHT_PASSWORD:
            raise InvalidApiKeyCredentialsError
        return _ISSUED


def _request(identifier: str, password: str) -> IssueApiKeyRequest:
    return IssueApiKeyRequest(identifier=identifier, password=password, expires_in_days=30)


@pytest.fixture
def issue_api_key() -> _RecordingIssueApiKey:
    return _RecordingIssueApiKey()


@pytest.fixture
def store() -> InMemoryRateLimitStore:
    return InMemoryRateLimitStore()


@pytest.fixture
def sut(issue_api_key: _RecordingIssueApiKey, store: InMemoryRateLimitStore) -> RateLimitedIssueApiKey:
    limiter = RateLimiter(store=store, clock=StubUtcClock(), hasher=StubRateLimitKeyHasher())
    return RateLimitedIssueApiKey(issue_api_key=issue_api_key, rate_limiter=limiter, limits=_LIMITS)


async def _fail(sut: RateLimitedIssueApiKey, identifier: str, client_ip: str) -> None:
    """One wrong password, which IssueApiKey refuses with its usual 401 error."""
    with pytest.raises(InvalidApiKeyCredentialsError):
        await sut.execute(_request(identifier, _WRONG_PASSWORD), client_ip=client_ip)


@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
async def test_an_attempt_under_both_limits_reaches_issue_api_key_and_returns_its_answer(
    sut: RateLimitedIssueApiKey, issue_api_key: _RecordingIssueApiKey
) -> None:
    request = _request("alice1", _RIGHT_PASSWORD)

    issued = await sut.execute(request, client_ip="203.0.113.7")

    assert issued == _ISSUED
    assert issue_api_key.attempts == [request]


@pytest.mark.story("SEC.D1.AT.J1.A1")
async def test_past_the_username_limit_an_attempt_is_refused_before_any_password_check(
    sut: RateLimitedIssueApiKey, issue_api_key: _RecordingIssueApiKey
) -> None:
    # 3 failures for alice1, each from a different address so only the username's count fills.
    for last_part in (1, 2, 3):
        await _fail(sut, "alice1", f"203.0.113.{last_part}")

    # The 4th is refused even with the right password, and never reaches IssueApiKey: no password
    # is checked, so a refused guess costs no bcrypt and can't confirm a right password.
    with pytest.raises(RateLimitExceededError) as refused:
        await sut.execute(_request("alice1", _RIGHT_PASSWORD), client_ip="203.0.113.4")

    assert len(issue_api_key.attempts) == 3
    # The whole window, a fixed value, as at the login.
    assert refused.value.retry_after_seconds == 900


@pytest.mark.story("SEC.D1.AT.J1.A2")
async def test_past_the_ip_limit_attempts_are_refused_whatever_the_username(
    sut: RateLimitedIssueApiKey, issue_api_key: _RecordingIssueApiKey
) -> None:
    # One common password tried against many usernames from one address.
    for number in range(1, 6):
        await _fail(sut, f"user{number}x", "203.0.113.7")

    with pytest.raises(RateLimitExceededError):
        await sut.execute(_request("user6x", _WRONG_PASSWORD), client_ip="203.0.113.7")

    assert len(issue_api_key.attempts) == 5


@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
async def test_a_successful_attempt_clears_the_username_and_gives_back_its_ip_hit(
    sut: RateLimitedIssueApiKey, store: InMemoryRateLimitStore
) -> None:
    # 2 failures, then the owner gets a key with the right password: their username's count starts
    # again from zero (NIST SP 800-63B), and the address keeps only its 2 failures.
    await _fail(sut, "alice1", "203.0.113.7")
    await _fail(sut, "alice1", "203.0.113.7")
    await sut.execute(_request("alice1", _RIGHT_PASSWORD), client_ip="203.0.113.7")

    # The store holds one bucket per count that still has hits: the address's 2, and no username.
    assert sorted(store.counts.values()) == [2]


@pytest.mark.story("SEC.D1.AT.J1.A1")
async def test_an_email_counts_once_however_it_is_typed(sut: RateLimitedIssueApiKey) -> None:
    # Keyed the way the login keys it (Decision 32): an email is trimmed and lowercased, so these
    # three spellings are one count, and the same count as the login's for that address.
    await _fail(sut, "Alice@Example.com", "203.0.113.1")
    await _fail(sut, " alice@example.com", "203.0.113.2")
    await _fail(sut, "ALICE@EXAMPLE.COM ", "203.0.113.3")

    with pytest.raises(RateLimitExceededError):
        await sut.execute(_request("alice@example.com", _RIGHT_PASSWORD), client_ip="203.0.113.4")


@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
async def test_switched_off_every_attempt_reaches_issue_api_key_and_nothing_is_counted(
    issue_api_key: _RecordingIssueApiKey,
) -> None:
    # RATE_LIMIT_LOGIN_ENABLED=false (Decision 55) switches these limits off with the login's.
    store = InMemoryRateLimitStore()
    limiter = RateLimiter(store=store, clock=StubUtcClock(), hasher=StubRateLimitKeyHasher())
    sut = RateLimitedIssueApiKey(
        issue_api_key=issue_api_key, rate_limiter=limiter, limits=replace(_LIMITS, enabled=False)
    )

    for _ in range(4):
        await _fail(sut, "alice1", "203.0.113.7")
    issued = await sut.execute(_request("alice1", _RIGHT_PASSWORD), client_ip="203.0.113.7")

    assert issued == _ISSUED
    assert len(issue_api_key.attempts) == 5
    assert store.counts == {}
