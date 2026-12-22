"""
Deleting my own account (docs/plans/17-security.md, Step 5d; Decisions 79 and 80).

DeleteMyAccount lives beside the original author's ChangePassword, the same kind of operation: my
own account, behind my current password, ending my session. It asks every module's
AccountDeletionParticipant what I'm the last owner of (Organizations: the organizations I'm the
last active Owner of), refuses while there is any unless I ticked the box to delete them too, then
lets each participant delete them, erases the account (the user row, whose cascades remove its
sessions, API keys, memberships and invitations, and the outbox rows that name me), raises
AccountDeletedEvent for the confirmation email, and clears my session cookie.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.base.core.commands.ports.account_eraser import AccountEraser
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.entities.user import User
from app.base.core.common.events.account_deleted import AccountDeletedEvent
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.ports.account_deletion_participant import (
    AccountDeletionParticipant,
    AccountDeletionParticipants,
    SoleOwnedItem,
)
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.raw_password import RawPassword
from app.base.core.common.value_objects.username import Username
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.auth_ctx.exceptions import ReAuthenticationError
from app.base.outbound.auth_ctx.handlers.delete_my_account import (
    DeleteMyAccount,
    DeleteMyAccountRequest,
    SoleOwnedItemsError,
)
from app.base.outbound.auth_ctx.service import AuthService
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager, FakeUtcTimer
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_user, create_user_service
from tests.base.unit.core.common.services.stubs import StubPasswordHasher

# Deleting my account (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A3")

NOW = datetime(2026, 6, 1, 12, 0, tzinfo=UTC)
_PASSWORD = "SpideySense2024!"
_USERNAME = "peter-parker"
_EMAIL = "peter.parker@dailybugle.com"


def _item(name: str) -> SoleOwnedItem:
    return SoleOwnedItem(kind="organization", id=uuid4(), name=name)


@dataclass(frozen=True, slots=True, kw_only=True)
class _ItemDeletedEvent(DomainEvent):
    """Stands in for a module's own event (Organizations' OrganizationDeletedEvent): base's tests
    never import a module, just as base's code never does."""

    item_id: UUID


class _FakeParticipant(AccountDeletionParticipant):
    """A module's participant: reports what the user is the last owner of, logs each call in the
    shared order, and hands back one event for each item it deleted."""

    def __init__(self, calls: list[str], label: str, items: list[SoleOwnedItem]) -> None:
        self._calls = calls
        self._label = label
        self._items = items

    async def sole_owned_items(self, user_id: UserId) -> list[SoleOwnedItem]:
        self._calls.append(f"{self._label}: list")
        return self._items

    async def delete_sole_owned_items(self, user_id: UserId) -> list[DomainEvent]:
        self._calls.append(f"{self._label}: delete")
        return [_ItemDeletedEvent(occurred_at=NOW, item_id=item.id) for item in self._items]


class _FakeAccountEraser(AccountEraser):
    def __init__(self, calls: list[str]) -> None:
        self._calls = calls
        self.erased: list[User] = []

    async def erase(self, user: User) -> None:
        self._calls.append("erase")
        self.erased.append(user)


class _RecordingAuthService(AuthService):
    """Stands in for the original author's AuthService: only logging the session out is used."""

    def __init__(self, calls: list[str]) -> None:
        self._calls = calls

    async def logout_current_session(self) -> None:
        self._calls.append("logout")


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
    """peter-parker, logged in, whose password is _PASSWORD. Each participant is given the items
    it reports, in order: one participant per module that holds per-user data."""

    def __init__(self, *participant_items: list[SoleOwnedItem]) -> None:
        self.calls: list[str] = []
        self.user = create_user(username=Username(_USERNAME), email=Email(_EMAIL))
        self.eraser = _FakeAccountEraser(self.calls)
        self.event_dispatcher = _LoggingEventDispatcher(self.calls)
        participants = tuple(
            _FakeParticipant(self.calls, f"participant {index}", items)
            for index, items in enumerate(participant_items, start=1)
        )
        self.sut = DeleteMyAccount(
            current_user_service=create_current_user_service(self.user),
            user_service=create_user_service(),
            participants=AccountDeletionParticipants(participants),
            account_eraser=self.eraser,
            utc_timer=FakeUtcTimer(UtcDatetime(NOW)),
            transaction_manager=_LoggingTransactionManager(self.calls),
            event_dispatcher=self.event_dispatcher,
            auth_service=_RecordingAuthService(self.calls),
        )

    async def set_known_password(self) -> None:
        # The stub hasher is deterministic, so a hash made from _PASSWORD here is what
        # is_password_valid() checks against, for real.
        self.user.password_hash = await StubPasswordHasher().hash(RawPassword(_PASSWORD))


async def test_a_wrong_password_is_refused_and_nothing_is_deleted() -> None:
    # Deleting needs my password, so a stolen session alone can't delete my account.
    harness = _Harness([_item("Avengers")])
    await harness.set_known_password()

    with pytest.raises(ReAuthenticationError):
        await harness.sut.execute(DeleteMyAccountRequest(password="Wrong-Password-1"))

    assert harness.calls == []


async def test_while_i_am_the_last_owner_of_something_it_is_refused_with_the_list() -> None:
    # Without the box, every module's sole-owned items come back, so a frontend can show them.
    avengers, x_men, documents = _item("Avengers"), _item("X-Men"), _item("Shared drive")
    harness = _Harness([avengers, x_men], [documents])
    await harness.set_known_password()

    with pytest.raises(SoleOwnedItemsError) as refused:
        await harness.sut.execute(DeleteMyAccountRequest(password=_PASSWORD))

    assert refused.value.items == [avengers, x_men, documents]
    # Only asked; nothing deleted, erased or committed.
    assert harness.calls == ["participant 1: list", "participant 2: list"]


async def test_with_the_box_ticked_my_sole_owned_items_go_then_my_account() -> None:
    harness = _Harness([_item("Avengers")], [])
    await harness.set_known_password()

    await harness.sut.execute(DeleteMyAccountRequest(password=_PASSWORD, delete_sole_owned=True))

    # Each participant deletes what I was the last owner of, then the account is erased; the
    # confirmation email is staged before the commit (with Celery on, its outbox row commits with
    # the deletion), the cookie is cleared after it, and the email is dispatched last.
    assert harness.calls == [
        "participant 1: list",
        "participant 2: list",
        "participant 1: delete",
        "participant 2: delete",
        "erase",
        "stage",
        "commit",
        "logout",
        "dispatch",
    ]
    assert harness.eraser.erased == [harness.user]


@pytest.mark.story("SCH.D4.SY.J1.A1")
async def test_the_events_for_what_participants_deleted_go_out_with_the_account_deletion() -> None:
    # A participant can't dispatch after the commit, which is this handler's: so it hands back the
    # events for what it deleted (Organizations: one per organization, for the search index;
    # docs/plans/11-search.md, Step 11; Decision 18), staged and dispatched with the confirmation.
    avengers = _item("Avengers")
    harness = _Harness([avengers], [])
    await harness.set_known_password()

    await harness.sut.execute(DeleteMyAccountRequest(password=_PASSWORD, delete_sole_owned=True))

    expected = [
        _ItemDeletedEvent(occurred_at=NOW, item_id=avengers.id),
        AccountDeletedEvent(occurred_at=NOW, user_id=harness.user.id_, username=_USERNAME, email=_EMAIL),
    ]
    assert harness.event_dispatcher.staged == expected
    assert harness.event_dispatcher.dispatched == expected


async def test_with_nothing_sole_owned_no_box_is_needed_and_nothing_else_is_deleted() -> None:
    harness = _Harness([], [])
    await harness.set_known_password()

    await harness.sut.execute(DeleteMyAccountRequest(password=_PASSWORD))

    assert harness.calls == [
        "participant 1: list",
        "participant 2: list",
        "erase",
        "stage",
        "commit",
        "logout",
        "dispatch",
    ]


async def test_the_confirmation_email_goes_to_the_address_the_account_had() -> None:
    # Regulation 3.6: a written answer to a deletion request. The event carries the address, since
    # the account is gone by the time the email is sent.
    harness = _Harness()
    await harness.set_known_password()

    await harness.sut.execute(DeleteMyAccountRequest(password=_PASSWORD))

    assert harness.event_dispatcher.dispatched == [
        AccountDeletedEvent(occurred_at=NOW, user_id=harness.user.id_, username=_USERNAME, email=_EMAIL),
    ]
