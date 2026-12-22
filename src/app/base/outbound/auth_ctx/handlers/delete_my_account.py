"""
Deleting my own account (docs/plans/17-security.md, Step 5d; Decisions 79 and 80;
SEC.D5.US.J1.A3, POPIA s24).

Beside the original author's ChangePassword, the same kind of operation: my own account, behind my
current password, ending my session through his AuthService.
"""

import logging
from dataclasses import dataclass
from typing import ClassVar

from app.base.core.commands.ports.account_eraser import AccountEraser
from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.events.account_deleted import AccountDeletedEvent
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.exceptions import BaseError
from app.base.core.common.ports.account_deletion_participant import AccountDeletionParticipants, SoleOwnedItem
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.raw_password import RawPassword
from app.base.outbound.auth_ctx.exceptions import ReAuthenticationError
from app.base.outbound.auth_ctx.service import AuthService

logger = logging.getLogger(__name__)

SOLE_OWNED_MESSAGE = (
    "You're the last owner of something that would be left without one. Hand it over first, "
    "or ask to delete it with your account."
)


class SoleOwnedItemsError(BaseError):
    """Deleting the account would leave these without an owner (409, with the list, which the
    route answers itself)."""

    default_message: ClassVar[str] = SOLE_OWNED_MESSAGE

    def __init__(self, items: list[SoleOwnedItem]) -> None:
        super().__init__()
        self.items = items


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteMyAccountRequest:
    password: str
    # The box: "also delete what I'm the last owner of". Off by default, so nothing a user runs
    # is deleted unless they asked for it.
    delete_sole_owned: bool = False


class DeleteMyAccount:
    """
    - Open to authenticated users.
    - Deletes the caller's own account for good, behind their current password.
    - Refused (409, with the list) while the caller is the last owner of
      something, such as an organization, unless they ask to delete it too.
    - Ends the caller's session, and emails them a confirmation.
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        user_service: UserService,
        participants: AccountDeletionParticipants,
        account_eraser: AccountEraser,
        utc_timer: UtcTimer,
        transaction_manager: TransactionManager,
        event_dispatcher: EventDispatcher,
        auth_service: AuthService,
    ) -> None:
        self._current_user_service = current_user_service
        self._user_service = user_service
        self._participants = participants
        self._account_eraser = account_eraser
        self._utc_timer = utc_timer
        self._transaction_manager = transaction_manager
        self._event_dispatcher = event_dispatcher
        self._auth_service = auth_service

    async def execute(self, request: DeleteMyAccountRequest) -> None:
        logger.info("Delete my account: started.")

        current_user = await self._current_user_service.get_current_user(for_update=True)
        # The password first, so a stolen session alone can't delete the account, nor learn what
        # its owner runs (OWASP Top 10:2025 A07; ChangePassword's answer, 403).
        password = RawPassword(request.password)
        if not await self._user_service.is_password_valid(current_user, password):
            raise ReAuthenticationError

        # Every module's sole-owned items, in registration order.
        items = [
            item for participant in self._participants for item in await participant.sole_owned_items(current_user.id_)
        ]
        if items and not request.delete_sole_owned:
            raise SoleOwnedItemsError(items)
        # Each participant hands back the events for what it deleted (docs/plans/11-search.md,
        # Step 11): they go out with this deletion's own, since the commit is this handler's.
        events: list[DomainEvent] = []
        if items:
            for participant in self._participants:
                events.extend(await participant.delete_sole_owned_items(current_user.id_))

        # Read before the row goes: the confirmation email needs them afterwards.
        events.append(
            AccountDeletedEvent(
                occurred_at=self._utc_timer.now.value,
                user_id=current_user.id_,
                username=current_user.username.value,
                email=current_user.email.value,
            )
        )
        await self._account_eraser.erase(current_user)
        # Staged after the erase, which deletes the outbox rows naming the user, so the
        # confirmation's own row isn't among them; with Celery on it commits with the deletion.
        await self._event_dispatcher.stage(events)
        await self._transaction_manager.commit()

        # The session row went with the account (a cascade); this clears the cookie too.
        await self._auth_service.logout_current_session()
        await self._event_dispatcher.dispatch(events)

        logger.info("Delete my account: done, for user %s.", current_user.id_)
