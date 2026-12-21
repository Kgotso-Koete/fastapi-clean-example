"""
"Your password was changed" around the original ChangePassword (docs/plans/17-security.md, Step 4h;
Decision 71).

NotifyingChangePassword runs the original author's ChangePassword unchanged, and only once it has
succeeded raises PasswordChangedEvent, in a transaction of its own, so the owner is emailed. The
original is stood in for by _RecordingChangePassword, which can succeed or refuse; its own
dependencies (the database, bcrypt, sessions) are left out, since the wrapper only calls execute().
"""

from datetime import UTC, datetime

import pytest

from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.events.password_changed import PasswordChangedEvent
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.username import Username
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.auth_ctx.exceptions import ReAuthenticationError
from app.base.outbound.auth_ctx.handlers.change_password import ChangePassword, ChangePasswordRequest
from app.base.outbound.auth_ctx.handlers.notifying_change_password import NotifyingChangePassword
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager, FakeUtcTimer
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_user

# The "your password was changed" email (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D4.SY.J1.A1")

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
_USERNAME = "peter-parker"
_EMAIL = "peter.parker@dailybugle.com"
_REQUEST = ChangePasswordRequest(current_password="SpideySense2024!", new_password="SpideySense2025!")


class _RecordingChangePassword(ChangePassword):
    """Stands in for the original ChangePassword: logs that it ran, and refuses when told to."""

    def __init__(self, calls: list[str], *, refuse: bool = False) -> None:
        self._calls = calls
        self._refuse = refuse

    async def execute(self, request: ChangePasswordRequest) -> None:
        self._calls.append("change")
        if self._refuse:
            # The original's answer to a wrong current password (403).
            raise ReAuthenticationError


class _LoggingEventDispatcher(EventDispatcher):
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
    def __init__(self, calls: list[str]) -> None:
        super().__init__()
        self._calls = calls

    async def commit(self) -> None:
        self._calls.append("commit")
        await super().commit()


class _Harness:
    def __init__(self, *, refuse: bool = False) -> None:
        self.calls: list[str] = []
        self.user = create_user(username=Username(_USERNAME), email=Email(_EMAIL))
        self.event_dispatcher = _LoggingEventDispatcher(self.calls)
        self.sut = NotifyingChangePassword(
            change_password=_RecordingChangePassword(self.calls, refuse=refuse),
            current_user_service=create_current_user_service(self.user),
            utc_timer=FakeUtcTimer(UtcDatetime(NOW)),
            transaction_manager=_LoggingTransactionManager(self.calls),
            event_dispatcher=self.event_dispatcher,
        )


async def test_a_successful_change_raises_the_event_for_the_owner() -> None:
    harness = _Harness()

    await harness.sut.execute(_REQUEST)

    [event] = harness.event_dispatcher.dispatched
    assert isinstance(event, PasswordChangedEvent)
    assert event.user_id == harness.user.id_
    assert event.username == _USERNAME
    assert event.email == _EMAIL
    assert event.occurred_at == NOW


async def test_the_event_is_raised_only_after_the_change_and_committed_on_its_own() -> None:
    harness = _Harness()

    await harness.sut.execute(_REQUEST)

    # The original commits the new password itself; the email's outbox row then commits in a
    # second transaction (the accepted gap of Decision 71).
    assert harness.calls == ["change", "stage", "commit", "dispatch"]


async def test_a_refused_change_raises_no_event_and_passes_the_error_on() -> None:
    harness = _Harness(refuse=True)

    with pytest.raises(ReAuthenticationError):
        await harness.sut.execute(_REQUEST)

    # Nothing changed, so there's nothing to warn the owner about.
    assert harness.calls == ["change"]
