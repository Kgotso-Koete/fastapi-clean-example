from abc import abstractmethod
from typing import Protocol

from app.base.core.common.entities.user import User
from app.base.core.common.value_objects.username import Username


class PublicUserProfileReader(Protocol):
    """
    Finds a person for someone who may have no account (docs/plans/18-public-profiles.md, Steps 11
    and 12; Decision 12). Its own port, of one method, because base's UserReader is the original
    author's and doesn't change.
    """

    @abstractmethod
    async def get_public_profile(self, username: Username) -> User | None:
        """The account, with its images, when it is active and its owner made its profile public;
        None when it is private, deactivated, or no account has this username, the three kept alike
        so nobody can tell them apart (PUB.D3.AT.J1.A1)."""
        ...
