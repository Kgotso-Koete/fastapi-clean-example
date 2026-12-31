import logging
from dataclasses import dataclass
from typing import TypedDict

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.user_profile_visibility_repository import UserProfileVisibilityRepository
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.value_objects.visibility import Visibility

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangeMyProfileVisibilityRequest:
    # No account in the request: a person changes only their own profile (PUB.D3.AT.J1.A3).
    visibility: Visibility


class ChangeMyProfileVisibilityResponse(TypedDict):
    visibility: Visibility


class ChangeMyProfileVisibility:
    """
    - Makes the caller's own profile public, or private again (docs/plans/18-public-profiles.md,
      Step 9; PUB.D2.US.J1.A1, A2).
    - Open to any logged-in, active user, for themselves only.
    - Setting the value it already has is accepted and changes nothing.
    - Kept beside the user, not on User, which is the original author's and doesn't change
      (Decision 4).
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        user_profile_visibility_repository: UserProfileVisibilityRepository,
        transaction_manager: TransactionManager,
    ) -> None:
        self._current_user_service = current_user_service
        self._user_profile_visibility_repository = user_profile_visibility_repository
        self._transaction_manager = transaction_manager

    async def execute(self, request: ChangeMyProfileVisibilityRequest) -> ChangeMyProfileVisibilityResponse:
        logger.info("Change my profile visibility: started.")
        current_user = await self._current_user_service.get_current_user()

        await self._user_profile_visibility_repository.set_visibility(current_user.id_, request.visibility)
        await self._transaction_manager.commit()

        logger.info("Change my profile visibility: done, now %s.", request.visibility.value)
        return ChangeMyProfileVisibilityResponse(visibility=request.visibility)
