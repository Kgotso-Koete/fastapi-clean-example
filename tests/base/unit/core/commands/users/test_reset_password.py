from datetime import UTC, datetime, timedelta

import pytest

from app.base.core.commands.ports.user_tx_storage import UserTxStorage
from app.base.core.commands.reset_password import ResetPassword, ResetPasswordRequest
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.entities.user import User
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.events.password_changed import PasswordChangedEvent
from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.ports.access_revoker import AccessRevoker
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.ports.one_time_token_hasher import OneTimeTokenHash
from app.base.core.common.services.rate_limiter import LoginRateLimits, RateLimiter, RateLimitRule, login_count_key
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.one_time_token import OneTimeToken
from app.base.core.common.value_objects.raw_password import RawPassword
from app.base.core.common.value_objects.username import Username
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager, FakeUtcTimer
from tests.base.unit.core.commands.users.factories import FakeOneTimeTokenHasher, FakePasswordResetTokenStore
from tests.base.unit.core.common.services.factories import create_user, create_user_service
from tests.base.unit.core.common.services.stubs import (
    InMemoryRateLimitStore,
    StubRateLimitKeyHasher,
    StubUtcClock,
)

# Resetting a forgotten password by email (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D4.US.J1.A1")

# ResetPassword (docs/plans/17-security.md, Step 4b): the second half of a password reset. The
# link's token and a new password come back; if the token is one we stored, still in time and not
# used, the password changes, every session ends, and the account's login counts are cleared
# (SEC.D1.AT.J1.A1), so the owner isn't still locked out by an attacker's guesses. API keys stay, as
# is the convention (Decision 11). Every refused token gets the same message, whatever was wrong
# with it, so the answer doesn't say whether a token ever existed.

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
_TOKEN = OneTimeToken.generate()
_NEW_PASSWORD = "Brand-New-Secret-42"
_USERNAME = "peter-parker"
_EMAIL = "peter.parker@dailybugle.com"
_INVALID_LINK = "This link is invalid or has expired."

_WINDOW = timedelta(minutes=15)
_LOGIN_LIMITS = LoginRateLimits(
    per_username=RateLimitRule(name="login-per-username", limit=3, window=_WINDOW),
    per_ip=RateLimitRule(name="login-per-ip", limit=5, window=_WINDOW),
)


class _FakeUserTxStorage(UserTxStorage):
    """Holds users by id."""

    def __init__(self, users: list[User]) -> None:
        self._users = {user.id_: user for user in users}

    def add(self, user: User) -> None:
        raise NotImplementedError

    async def get_by_id(self, user_id: UserId, *, for_update: bool = False) -> User | None:
        return self._users.get(user_id)


class _LoggingTransactionManager(FakeTransactionManager):
    """The shared fake, also logging each commit in the shared order."""

    def __init__(self, calls: list[str]) -> None:
        super().__init__()
        self._calls = calls

    async def commit(self) -> None:
        self._calls.append("commit")
        await super().commit()


class _LoggingEventDispatcher(EventDispatcher):
    """Keeps the events it was given, and logs stage and dispatch in the shared order."""

    def __init__(self, calls: list[str]) -> None:
        self._calls = calls
        self.staged: list[DomainEvent] = []
        self.dispatched: list[DomainEvent] = []

    async def stage(self, events: list[DomainEvent]) -> None:
        self._calls.append("stage")
        self.staged.extend(events)

    async def dispatch(self, events: list[DomainEvent]) -> None:
        self._calls.append("dispatch")
        self.dispatched.extend(events)


class _LoggingAccessRevoker(AccessRevoker):
    """Remembers whose access it was asked to end, and logs it in the shared order."""

    def __init__(self, calls: list[str]) -> None:
        self._calls = calls
        self.revoked: list[UserId] = []

    async def remove_all_user_access(self, user_id: UserId) -> None:
        self._calls.append("revoke")
        self.revoked.append(user_id)


class _LoggingRateLimitStore(InMemoryRateLimitStore):
    """The in-memory counts, also logging each clear in the shared order."""

    def __init__(self, calls: list[str]) -> None:
        super().__init__()
        self._calls = calls

    async def clear(self, *, key: str) -> None:
        self._calls.append("clear")
        await super().clear(key=key)


class _Harness:
    """
    peter-parker, with a reset token stored for him that expires at `expires_at` (30 minutes from
    NOW by default). The real UserService (with a stub hasher) and the real RateLimiter run, so a
    test can check the password and the counts themselves.
    """

    def __init__(self, *, expires_at: datetime = NOW + timedelta(minutes=30), is_active: bool = True) -> None:
        self.calls: list[str] = []
        self.user = create_user(username=Username(_USERNAME), email=Email(_EMAIL), is_active=is_active)
        self.user_service = create_user_service()
        self.token_store = FakePasswordResetTokenStore(self.calls)
        self.token_store.tokens[OneTimeTokenHash(f"hashed:{_TOKEN.value}")] = (self.user.id_, UtcDatetime(expires_at))
        self.rate_limit_store = _LoggingRateLimitStore(self.calls)
        self.rate_limiter = RateLimiter(
            store=self.rate_limit_store,
            clock=StubUtcClock(),
            hasher=StubRateLimitKeyHasher(),
        )
        self.access_revoker = _LoggingAccessRevoker(self.calls)
        self.transaction_manager = _LoggingTransactionManager(self.calls)
        self.event_dispatcher = _LoggingEventDispatcher(self.calls)
        self.sut = ResetPassword(
            token_hasher=FakeOneTimeTokenHasher(),
            token_store=self.token_store,
            user_tx_storage=_FakeUserTxStorage([self.user]),
            user_service=self.user_service,
            utc_timer=FakeUtcTimer(UtcDatetime(NOW)),
            transaction_manager=self.transaction_manager,
            access_revoker=self.access_revoker,
            rate_limiter=self.rate_limiter,
            login_limits=_LOGIN_LIMITS,
            event_dispatcher=self.event_dispatcher,
        )

    async def has_new_password(self) -> bool:
        return await self.user_service.is_password_valid(self.user, RawPassword(_NEW_PASSWORD))


async def test_a_stored_token_sets_the_new_password_and_ends_every_session() -> None:
    harness = _Harness()

    await harness.sut.execute(ResetPasswordRequest(token=_TOKEN.value, new_password=_NEW_PASSWORD))

    assert await harness.has_new_password()
    assert harness.transaction_manager.commit_call_count == 1
    assert harness.access_revoker.revoked == [harness.user.id_]


async def test_the_token_works_only_once() -> None:
    harness = _Harness()
    await harness.sut.execute(ResetPasswordRequest(token=_TOKEN.value, new_password=_NEW_PASSWORD))

    # Someone who saw the link afterwards (a shared computer's history, a forwarded email) can't
    # use it again.
    with pytest.raises(BusinessTypeError, match=_INVALID_LINK):
        await harness.sut.execute(ResetPasswordRequest(token=_TOKEN.value, new_password="Another-Secret-42!"))

    assert await harness.has_new_password()


async def test_an_expired_token_changes_nothing() -> None:
    # Expired one second before NOW.
    harness = _Harness(expires_at=NOW - timedelta(seconds=1))

    with pytest.raises(BusinessTypeError, match=_INVALID_LINK):
        await harness.sut.execute(ResetPasswordRequest(token=_TOKEN.value, new_password=_NEW_PASSWORD))

    assert not await harness.has_new_password()
    assert "commit" not in harness.calls
    assert harness.access_revoker.revoked == []


async def test_a_token_is_expired_at_the_exact_moment_it_expires() -> None:
    harness = _Harness(expires_at=NOW)

    with pytest.raises(BusinessTypeError, match=_INVALID_LINK):
        await harness.sut.execute(ResetPasswordRequest(token=_TOKEN.value, new_password=_NEW_PASSWORD))

    assert not await harness.has_new_password()


async def test_a_well_formed_token_that_was_never_stored_gets_the_same_message() -> None:
    harness = _Harness()

    with pytest.raises(BusinessTypeError, match=_INVALID_LINK):
        await harness.sut.execute(
            ResetPasswordRequest(token=OneTimeToken.generate().value, new_password=_NEW_PASSWORD),
        )

    assert not await harness.has_new_password()
    assert "commit" not in harness.calls


async def test_a_malformed_token_gets_the_same_message_and_reaches_no_store() -> None:
    harness = _Harness()

    with pytest.raises(BusinessTypeError, match=_INVALID_LINK):
        await harness.sut.execute(ResetPasswordRequest(token="too-short", new_password=_NEW_PASSWORD))

    assert harness.calls == []


async def test_a_weak_new_password_is_refused_before_the_token_is_used() -> None:
    harness = _Harness()

    # RawPassword's own rules refuse it (400), and the link still works for a second try with a
    # stronger password.
    with pytest.raises(BusinessTypeError):
        await harness.sut.execute(ResetPasswordRequest(token=_TOKEN.value, new_password="short"))
    assert harness.calls == []

    await harness.sut.execute(ResetPasswordRequest(token=_TOKEN.value, new_password=_NEW_PASSWORD))
    assert await harness.has_new_password()


async def test_a_deactivated_account_gets_the_same_message_and_keeps_its_password() -> None:
    # Deactivated after the email went out: the link mustn't bring it back to life.
    harness = _Harness(is_active=False)

    with pytest.raises(BusinessTypeError, match=_INVALID_LINK):
        await harness.sut.execute(ResetPasswordRequest(token=_TOKEN.value, new_password=_NEW_PASSWORD))

    assert not await harness.has_new_password()
    assert "commit" not in harness.calls


async def test_clears_the_login_counts_for_the_username_and_the_email_only() -> None:
    harness = _Harness()
    # Failed logins typed as the username, as the email, and against someone else.
    rule = _LOGIN_LIMITS.per_username
    await harness.rate_limiter.hit(rule, login_count_key(_USERNAME))
    await harness.rate_limiter.hit(rule, login_count_key(_EMAIL))
    await harness.rate_limiter.hit(rule, login_count_key("someone-else"))

    await harness.sut.execute(ResetPasswordRequest(token=_TOKEN.value, new_password=_NEW_PASSWORD))

    # Only someone-else's count is left (StubRateLimitKeyHasher's key, as RateLimiter builds it).
    someone_elses_key = StubRateLimitKeyHasher().hash(f"{rule.name}:someone-else")
    assert [key for key, _ in harness.rate_limit_store.counts] == [someone_elses_key]


async def test_uses_the_token_then_clears_counts_then_commits_then_ends_sessions() -> None:
    harness = _Harness()

    await harness.sut.execute(ResetPasswordRequest(token=_TOKEN.value, new_password=_NEW_PASSWORD))

    # The counts are cleared before the commit: if their store is down, the reset fails, the token
    # comes back with the rolled-back transaction, and the user can try again. The "password
    # changed" email is staged before the commit too, so it commits with the new password (Decision
    # 71). Sessions end only once the new password is committed, as SetUserPassword does.
    assert harness.calls == ["consume", "clear", "clear", "stage", "commit", "revoke", "dispatch"]


# The "your password was changed" email (SEC.D4.SY.J1.A1; Decision 71).
@pytest.mark.story("SEC.D4.SY.J1.A1")
async def test_a_reset_raises_the_password_changed_event_for_the_owner() -> None:
    harness = _Harness()

    await harness.sut.execute(ResetPasswordRequest(token=_TOKEN.value, new_password=_NEW_PASSWORD))

    [event] = harness.event_dispatcher.dispatched
    assert isinstance(event, PasswordChangedEvent)
    assert event.user_id == harness.user.id_
    assert event.username == _USERNAME
    assert event.email == _EMAIL
    assert event.occurred_at == NOW
    assert harness.event_dispatcher.staged == harness.event_dispatcher.dispatched


@pytest.mark.story("SEC.D4.SY.J1.A1")
async def test_a_refused_reset_raises_no_event() -> None:
    harness = _Harness(expires_at=NOW - timedelta(seconds=1))

    with pytest.raises(BusinessTypeError):
        await harness.sut.execute(ResetPasswordRequest(token=_TOKEN.value, new_password=_NEW_PASSWORD))

    # Nothing changed, so there's nothing to warn the owner about.
    assert harness.event_dispatcher.staged == []
    assert harness.event_dispatcher.dispatched == []
