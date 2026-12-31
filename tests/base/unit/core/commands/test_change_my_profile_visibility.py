import pytest

from app.base.core.commands.change_my_profile_visibility import (
    ChangeMyProfileVisibility,
    ChangeMyProfileVisibilityRequest,
)
from app.base.core.commands.ports.user_profile_visibility_repository import UserProfileVisibilityRepository
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.visibility import Visibility
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_user

# ChangeMyProfileVisibility (docs/plans/18-public-profiles.md, Step 9): a person makes their own
# profile public, or private again. Only their own: the request names no account (PUB.D3.AT.J1.A3).
pytestmark = [pytest.mark.story("PUB.D2.US.J1.A1"), pytest.mark.story("PUB.D2.US.J1.A2")]


class _RecordingUserProfileVisibilityRepository(UserProfileVisibilityRepository):
    """Records each choice written, in order, with the account it was written for."""

    def __init__(self) -> None:
        self.written: list[tuple[UserId, Visibility]] = []

    async def set_visibility(self, user_id: UserId, visibility: Visibility) -> None:
        self.written.append((user_id, visibility))


@pytest.mark.parametrize("visibility", [Visibility.PUBLIC, Visibility.PRIVATE])
async def test_it_records_the_callers_own_choice_commits_and_answers_it(visibility: Visibility) -> None:
    # Setting the value already in force is the same request, so PRIVATE on a private profile is
    # accepted too: the request says what the value should be.
    caller = create_user()
    repository = _RecordingUserProfileVisibilityRepository()
    transaction_manager = FakeTransactionManager()
    sut = ChangeMyProfileVisibility(
        current_user_service=create_current_user_service(caller),
        user_profile_visibility_repository=repository,
        transaction_manager=transaction_manager,
    )

    response = await sut.execute(ChangeMyProfileVisibilityRequest(visibility=visibility))

    assert response == {"visibility": visibility}
    assert repository.written == [(caller.id_, visibility)]
    assert transaction_manager.commit_call_count == 1
