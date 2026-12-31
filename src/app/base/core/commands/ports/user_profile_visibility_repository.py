from abc import abstractmethod
from typing import Protocol

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.visibility import Visibility


class UserProfileVisibilityRepository(Protocol):
    """
    Keeps a person's choice of who may see their profile (docs/plans/18-public-profiles.md, Step 8;
    Decisions 4 and 13), beside the original author's User, which doesn't change. An account that
    never chose is private: nothing is written for it.
    """

    @abstractmethod
    async def set_visibility(self, user_id: UserId, visibility: Visibility) -> None:
        """Records the account's choice, replacing any earlier one. Made permanent by the caller's
        commit, like every other change."""
        ...
