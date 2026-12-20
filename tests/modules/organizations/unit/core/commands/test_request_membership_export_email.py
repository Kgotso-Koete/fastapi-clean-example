import logging
from datetime import UTC, datetime

import pytest

from app.base.core.common.entities.user import User
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.modules.organizations.core.commands.request_membership_export_email import RequestMembershipExportEmail
from app.modules.organizations.core.common.events.membership_export_requested import MembershipExportRequestedEvent
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager, FakeUtcTimer
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_user

# Emailing my data export (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A1")

# RequestMembershipExportEmail (docs/plans/17-security.md, Step 5b-5; Decisions 72, 73 and 75):
# behind POST /organizations/memberships/export/email/. It only records the request as an event,
# so the route answers 202 at once; the handler builds and emails the CSV, in the Celery worker when
# CELERY_ENABLED=true, inline otherwise.

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)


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
    def __init__(self, caller: User) -> None:
        self.calls: list[str] = []
        self.event_dispatcher = _FakeEventDispatcher(self.calls)
        self.sut = RequestMembershipExportEmail(
            current_user_service=create_current_user_service(caller),
            utc_timer=FakeUtcTimer(UtcDatetime(NOW)),
            transaction_manager=_LoggingTransactionManager(self.calls),
            event_dispatcher=self.event_dispatcher,
        )


async def test_the_event_names_the_caller_and_their_email() -> None:
    caller = create_user(email=Email("peter.parker@dailybugle.com"))
    harness = _Harness(caller)

    await harness.sut.execute()

    # The handler reads this user's rows and sends to this address: the logged-in caller's own,
    # never one taken from the request.
    assert harness.event_dispatcher.dispatched == [
        MembershipExportRequestedEvent(occurred_at=NOW, user_id=caller.id_, email="peter.parker@dailybugle.com"),
    ]


async def test_each_emailed_export_is_logged_with_the_callers_user_id(caplog: pytest.LogCaptureFixture) -> None:
    # SEC.D5.US.J1.A1: "Each download and each emailed export is logged with my user id"
    # (Decision 78). The id, not the email address: the address is personal data the log needn't hold.
    caller = create_user()

    with caplog.at_level(logging.INFO):
        await _Harness(caller).sut.execute()

    assert str(caller.id_) in caplog.text


async def test_staged_before_the_commit_and_dispatched_after() -> None:
    harness = _Harness(create_user())

    await harness.sut.execute()

    # Staged first, so with Celery on its outbox row commits; dispatched after, like every other
    # event, so with Celery off the email goes only once the request's work is saved.
    assert harness.calls == ["stage", "commit", "dispatch"]
    assert harness.event_dispatcher.staged == harness.event_dispatcher.dispatched
