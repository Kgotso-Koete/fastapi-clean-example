"""
How deleting an account learns about a module's data (docs/plans/17-security.md, Step 5d;
Decision 79; SEC.D5.US.J1.A3).

Deleting an account is base's (base owns users), but what a user is the last owner of, and whether
it can go with them, is each module's: Organizations knows which organizations would be left with
no Owner. base may not import a module, so base owns this contract and each module implements it,
the same pattern as EmailSender. Each unit lists its participants in its main/module.py
(ACCOUNT_DELETION_PARTICIPANTS), and base's main/ collects them into AccountDeletionParticipants.
"""

from abc import abstractmethod
from dataclasses import dataclass
from typing import NewType, Protocol
from uuid import UUID

from app.base.core.common.entities.types_ import UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class SoleOwnedItem:
    """Something only this user can run, which their deletion would leave without an owner."""

    kind: str  # what it is, in the module's own word, e.g. "organization"
    id: UUID
    name: str  # what a frontend shows, so the user knows what they'd be deleting


class AccountDeletionParticipant(Protocol):
    """
    A module's part in deleting an account. Both steps run in the deletion's own transaction, so
    the module's changes and the account's deletion are committed together, or not at all.
    """

    @abstractmethod
    async def sole_owned_items(self, user_id: UserId) -> list[SoleOwnedItem]:
        """What this user is the last owner of: deleting the account is refused while there is
        any, unless the user chose to delete them too (409, with the list)."""
        ...

    @abstractmethod
    async def delete_sole_owned_items(self, user_id: UserId) -> None:
        """Delete what this user is the last owner of, with everything it owns, because the user
        chose to. Called just before the account itself is erased."""
        ...


# Every registered unit's participants, in registration order, built by base's main/.
AccountDeletionParticipants = NewType("AccountDeletionParticipants", tuple[AccountDeletionParticipant, ...])
