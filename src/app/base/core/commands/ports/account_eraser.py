from abc import abstractmethod
from typing import Protocol

from app.base.core.common.entities.user import User


class AccountEraser(Protocol):
    """
    Erases an account for good (docs/plans/17-security.md, Step 5d; SEC.D5.US.J1.A3).

    A port of its own rather than a delete on the original author's UserTxStorage, so his port
    stays as it was. Transactional: commit required.
    """

    @abstractmethod
    async def erase(self, user: User) -> None:
        """Deletes the user's row, whose cascades remove their sessions, API keys, memberships,
        invitations and reset token, and every event waiting in the outbox that names them (by
        id or email address), so no email about them is sent after they asked to be deleted."""
        ...
