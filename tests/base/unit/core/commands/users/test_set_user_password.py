"""
An admin setting a user's password ends every session of that user (docs/plans/17-security.md,
Step 4f; SEC.D4.AT.J1.A2).

SEC.D4.AT.J1.A2, an abuse case: an attacker wants to keep using an account after an admin has set a
new password on it, so that the owner's call for help doesn't shut them out. A user who finds their
account taken over asks an admin to set a new password; if the attacker's logged-in session kept
working, the new password would change nothing for them. So SetUserPassword (the original author's)
ends every session of the user it changed, through the AccessRevoker port, as the original author's
DeactivateUser already does. API keys are left alone, as is the convention (Decision 11): the web
app's and the CLI's AccessRevoker end sessions only.
"""

from datetime import UTC, datetime

import pytest

from app.base.core.commands.exceptions import UserNotFoundError
from app.base.core.commands.ports.user_tx_storage import UserTxStorage
from app.base.core.commands.set_user_password import SetUserPassword, SetUserPasswordRequest
from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.entities.types_ import UserId, UserRole
from app.base.core.common.entities.user import User
from app.base.core.common.ports.access_revoker import AccessRevoker
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager, FakeUtcTimer
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_raw_password, create_user, create_user_service

# Sessions end when an admin sets a password (SEC.D4.AT.J1.A2), part of an admin
# setting someone's password (docs/plans/user-stories/admin-user-stories.md).
pytestmark = [pytest.mark.story("SEC.D4.AT.J1.A2"), pytest.mark.story("ADM.D1.AD.J2.A3")]

_NOW = UtcDatetime(datetime(2026, 6, 1, 12, 0, tzinfo=UTC))


class _FakeUserTxStorage(UserTxStorage):
    """Holds users by id."""

    def __init__(self, users: list[User]) -> None:
        self._users = {user.id_: user for user in users}

    def add(self, user: User) -> None:
        raise NotImplementedError

    async def get_by_id(self, user_id: UserId, *, for_update: bool = False) -> User | None:
        return self._users.get(user_id)


class _RecordingAccessRevoker(AccessRevoker):
    """Remembers whose access it was asked to end, and whether the new password was committed by then."""

    def __init__(self, transaction_manager: FakeTransactionManager) -> None:
        self._transaction_manager = transaction_manager
        self.revoked: list[UserId] = []
        self.commits_before_revoking: list[int] = []

    async def remove_all_user_access(self, user_id: UserId) -> None:
        self.revoked.append(user_id)
        self.commits_before_revoking.append(self._transaction_manager.commit_call_count)


class _Harness:
    """A caller with `caller_role`, and a USER whose password is to be set."""

    def __init__(self, *, caller_role: UserRole = UserRole.ADMIN) -> None:
        self.caller = create_user(role=caller_role)
        self.target = create_user(role=UserRole.USER)
        self.transaction_manager = FakeTransactionManager()
        self.access_revoker = _RecordingAccessRevoker(self.transaction_manager)
        self.sut = SetUserPassword(
            current_user_service=create_current_user_service(self.caller),
            user_tx_storage=_FakeUserTxStorage([self.caller, self.target]),
            user_service=create_user_service(),
            utc_timer=FakeUtcTimer(_NOW),
            transaction_manager=self.transaction_manager,
            access_revoker=self.access_revoker,
        )


def _request(user_id: UserId) -> SetUserPasswordRequest:
    return SetUserPasswordRequest(user_id=user_id, password=create_raw_password().value.decode())


async def test_setting_a_password_ends_every_session_of_that_user() -> None:
    harness = _Harness()

    await harness.sut.execute(_request(harness.target.id_))

    assert harness.access_revoker.revoked == [harness.target.id_]
    # After the new password is committed, so a failure to save it never logs anyone out for nothing.
    assert harness.access_revoker.commits_before_revoking == [1]


async def test_a_caller_who_may_not_set_passwords_ends_no_session() -> None:
    harness = _Harness(caller_role=UserRole.USER)

    with pytest.raises(AuthorizationError):
        await harness.sut.execute(_request(harness.target.id_))

    assert harness.access_revoker.revoked == []


async def test_an_unknown_user_ends_no_session() -> None:
    harness = _Harness()
    nobody = create_user().id_

    with pytest.raises(UserNotFoundError):
        await harness.sut.execute(_request(nobody))

    assert harness.access_revoker.revoked == []
