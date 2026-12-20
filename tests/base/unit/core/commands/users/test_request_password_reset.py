from datetime import UTC, datetime, timedelta

import pytest

from app.base.core.commands.request_password_reset import (
    PasswordResetLinkUrl,
    PasswordResetTokenLifetime,
    RequestPasswordReset,
    RequestPasswordResetRequest,
)
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.events.password_reset_requested import PasswordResetRequestedEvent
from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.ports.one_time_token_hasher import OneTimeTokenHash
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.one_time_token import OneTimeToken
from app.base.core.common.value_objects.username import Username
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager, FakeUserFinder, FakeUtcTimer
from tests.base.unit.core.commands.users.factories import FakeOneTimeTokenHasher, FakePasswordResetTokenStore
from tests.base.unit.core.common.services.factories import create_user

# Resetting a forgotten password by email (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D4.US.J1.A1")

# RequestPasswordReset (docs/plans/17-security.md, Step 4b): the first half of a password reset.
# Someone types an email address; if an active account has it, a fresh token is made, only its
# hash is stored with an expiry, and an event carries the token to the email handler (Decision 70).
# Every other case does nothing and raises nothing, so the route answers the same whether or not
# the email has an account (SEC.D4.T2).

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
LIFETIME = PasswordResetTokenLifetime(timedelta(minutes=30))
# The frontend page the link opens (PASSWORD_RESET_LINK_URL); the token follows "#token=".
LINK_URL = PasswordResetLinkUrl("https://app.example.com/reset-password")
_LINK_PREFIX = f"{LINK_URL}#token="


def _token_in(event: DomainEvent) -> str:
    """The token the event's link carries, checking the link is built as the email needs it."""
    assert isinstance(event, PasswordResetRequestedEvent)
    assert event.reset_link.startswith(_LINK_PREFIX)
    return event.reset_link.removeprefix(_LINK_PREFIX)


_EMAIL = "peter.parker@dailybugle.com"
_USERNAME = "peter-parker"


class _FakeEventDispatcher(EventDispatcher):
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


class _LoggingTransactionManager(FakeTransactionManager):
    """The shared fake, also logging each commit in the shared order."""

    def __init__(self, calls: list[str]) -> None:
        super().__init__()
        self._calls = calls

    async def commit(self) -> None:
        self._calls.append("commit")
        await super().commit()


class _Harness:
    """RequestPasswordReset with fakes. `found=False` makes the email lookup find nobody;
    `is_active=False` makes it find a deactivated account."""

    def __init__(self, *, is_active: bool = True, found: bool = True) -> None:
        self.calls: list[str] = []
        self.user = create_user(username=Username(_USERNAME), email=Email(_EMAIL), is_active=is_active)
        self.user_finder = FakeUserFinder(self.user if found else None)
        self.token_store = FakePasswordResetTokenStore(self.calls)
        self.event_dispatcher = _FakeEventDispatcher(self.calls)
        self.transaction_manager = _LoggingTransactionManager(self.calls)
        self.sut = RequestPasswordReset(
            user_finder=self.user_finder,
            token_hasher=FakeOneTimeTokenHasher(),
            token_store=self.token_store,
            utc_timer=FakeUtcTimer(UtcDatetime(NOW)),
            transaction_manager=self.transaction_manager,
            event_dispatcher=self.event_dispatcher,
            token_lifetime=LIFETIME,
            link_url=LINK_URL,
        )


async def test_stores_only_the_tokens_hash_with_its_expiry_for_an_active_account() -> None:
    harness = _Harness()

    await harness.sut.execute(RequestPasswordResetRequest(email=_EMAIL))

    # One token kept, for this user, until now plus the lifetime; and it's the hash of the token
    # the event carries, never the token itself.
    [event] = harness.event_dispatcher.dispatched
    assert isinstance(event, PasswordResetRequestedEvent)
    assert harness.token_store.tokens == {
        OneTimeTokenHash(f"hashed:{_token_in(event)}"): (harness.user.id_, UtcDatetime(NOW + LIFETIME)),
    }


async def test_a_new_request_replaces_the_accounts_older_token() -> None:
    harness = _Harness()

    await harness.sut.execute(RequestPasswordResetRequest(email=_EMAIL))
    await harness.sut.execute(RequestPasswordResetRequest(email=_EMAIL))

    # Only the newest email's link works: the store was asked to replace, never to add.
    _, newest = harness.event_dispatcher.dispatched
    assert isinstance(newest, PasswordResetRequestedEvent)
    assert list(harness.token_store.tokens) == [OneTimeTokenHash(f"hashed:{_token_in(newest)}")]


async def test_the_event_carries_the_link_with_a_fresh_token_and_whom_to_email() -> None:
    harness = _Harness()

    await harness.sut.execute(RequestPasswordResetRequest(email=_EMAIL))

    [event] = harness.event_dispatcher.dispatched
    assert isinstance(event, PasswordResetRequestedEvent)
    assert event.user_id == harness.user.id_
    assert event.username == _USERNAME
    assert event.email == _EMAIL
    assert event.occurred_at == NOW
    # The link is the configured page, then "#token=" and a real token's shape (OneTimeToken
    # refuses anything else), so the email handler only has to send it.
    token = _token_in(event)
    assert OneTimeToken(token).value == token


async def test_the_link_never_shows_when_the_event_is_printed() -> None:
    harness = _Harness()

    await harness.sut.execute(RequestPasswordResetRequest(email=_EMAIL))

    # A log line or a traceback that prints the event mustn't give the link, or its token, away.
    [event] = harness.event_dispatcher.dispatched
    assert isinstance(event, PasswordResetRequestedEvent)
    assert _token_in(event) not in repr(event)


async def test_each_request_makes_a_different_token() -> None:
    harness = _Harness()

    await harness.sut.execute(RequestPasswordResetRequest(email=_EMAIL))
    await harness.sut.execute(RequestPasswordResetRequest(email=_EMAIL))

    first, second = harness.event_dispatcher.dispatched
    assert _token_in(first) != _token_in(second)


async def test_stores_and_stages_before_committing_and_dispatches_after() -> None:
    harness = _Harness()

    await harness.sut.execute(RequestPasswordResetRequest(email=_EMAIL))

    # The outbox row (staged) commits with the stored hash, in one transaction; the email goes
    # only once both are committed (the order HybridEventDispatcher asks for).
    assert harness.calls == ["replace", "stage", "commit", "dispatch"]
    assert harness.event_dispatcher.staged == harness.event_dispatcher.dispatched


async def test_looks_the_account_up_by_the_tidied_email() -> None:
    harness = _Harness()

    await harness.sut.execute(RequestPasswordResetRequest(email="  Peter.Parker@DailyBugle.com "))

    assert harness.user_finder.find_by_email_calls == [Email(_EMAIL)]


async def test_does_nothing_and_raises_nothing_for_an_email_with_no_account() -> None:
    harness = _Harness(found=False)

    await harness.sut.execute(RequestPasswordResetRequest(email=_EMAIL))

    # The same quiet answer as for a real account: nothing stored, sent or committed.
    assert harness.calls == []


async def test_does_nothing_and_raises_nothing_for_an_inactive_account() -> None:
    harness = _Harness(is_active=False)

    await harness.sut.execute(RequestPasswordResetRequest(email=_EMAIL))

    # A deactivated account can't log in, so a reset link would only lead to a refusal; and
    # answering differently would tell the caller the account exists.
    assert harness.calls == []


async def test_refuses_text_that_isnt_an_email_address() -> None:
    harness = _Harness()

    # The Email value object's own refusal (400): it says nothing about which accounts exist.
    with pytest.raises(BusinessTypeError):
        await harness.sut.execute(RequestPasswordResetRequest(email="not-an-email"))

    assert harness.calls == []
