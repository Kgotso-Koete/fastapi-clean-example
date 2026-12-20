"""
"Your password was changed" around the original SetUserPassword (docs/plans/17-security.md, Step 4h;
Decision 71).

NotifyingSetUserPassword runs the original author's SetUserPassword unchanged, and only once an
admin has set the password raises PasswordChangedEvent for the account's owner, in a transaction of
its own. The original is stood in for by _RecordingSetUserPassword, which can succeed or refuse.
"""

from datetime import UTC, datetime

import pytest

from app.base.core.commands.notifying_set_user_password import NotifyingSetUserPassword
from app.base.core.commands.ports.user_tx_storage import UserTxStorage
from app.base.core.commands.set_user_password import SetUserPassword, SetUserPasswordRequest
from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.entities.user import User
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.events.password_changed import PasswordChangedEvent
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.username import Username
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager, FakeUtcTimer
from tests.base.unit.core.common.services.factories import create_user

# The "your password was changed" email (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D4.SY.J1.A1")

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
_USERNAME = "peter-parker"
_EMAIL = "peter.parker@dailybugle.com"


class _RecordingSetUserPassword(SetUserPassword):
    """Stands in for the original SetUserPassword: logs that it ran, and refuses when told to."""

    def __init__(self, calls: list[str], *, refuse: bool = False) -> None:
        self._calls = calls
        self._refuse = refuse

    async def execute(self, request: SetUserPasswordRequest) -> None:
        self._calls.append("set")
        if self._refuse:
            # The original's answer to an admin acting on their own level or above (403).
            raise AuthorizationError


class _FakeUserTxStorage(UserTxStorage):
    """Holds users by id."""

    def __init__(self, users: list[User]) -> None:
        self._users = {user.id_: user for user in users}

    def add(self, user: User) -> None:
        raise NotImplementedError

    async def get_by_id(self, user_id: UserId, *, for_update: bool = False) -> User | None:
        return self._users.get(user_id)


class _LoggingEventDispatcher(EventDispatcher):
    def __init__(self, calls: list[str]) -> None:
        self._calls = calls
        self.dispatched: list[DomainEvent] = []

    async def stage(self, events: list[DomainEvent]) -> None:
        self._calls.append("stage")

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
    """An admin sets peter-parker's password; `refuse=True` makes the original refuse."""

    def __init__(self, *, refuse: bool = False) -> None:
        self.calls: list[str] = []
        self.target = create_user(username=Username(_USERNAME), email=Email(_EMAIL))
        self.event_dispatcher = _LoggingEventDispatcher(self.calls)
        self.sut = NotifyingSetUserPassword(
            set_user_password=_RecordingSetUserPassword(self.calls, refuse=refuse),
            user_tx_storage=_FakeUserTxStorage([self.target]),
            utc_timer=FakeUtcTimer(UtcDatetime(NOW)),
            transaction_manager=_LoggingTransactionManager(self.calls),
            event_dispatcher=self.event_dispatcher,
        )
        self.request = SetUserPasswordRequest(user_id=self.target.id_, password="SpideySense2026!")


async def test_an_admin_setting_a_password_raises_the_event_for_the_accounts_owner() -> None:
    harness = _Harness()

    await harness.sut.execute(harness.request)

    # The owner of the account is emailed, never the admin who acted.
    [event] = harness.event_dispatcher.dispatched
    assert isinstance(event, PasswordChangedEvent)
    assert event.user_id == harness.target.id_
    assert event.username == _USERNAME
    assert event.email == _EMAIL
    assert event.occurred_at == NOW


async def test_the_event_is_raised_only_after_the_password_is_set_and_committed_on_its_own() -> None:
    harness = _Harness()

    await harness.sut.execute(harness.request)

    assert harness.calls == ["set", "stage", "commit", "dispatch"]


async def test_a_refused_set_raises_no_event_and_passes_the_error_on() -> None:
    harness = _Harness(refuse=True)

    with pytest.raises(AuthorizationError):
        await harness.sut.execute(harness.request)

    assert harness.calls == ["set"]
