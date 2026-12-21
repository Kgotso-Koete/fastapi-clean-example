"""
"Your password was changed", wrapped around the original author's SetUserPassword
(docs/plans/17-security.md, Step 4h; Decision 71; SEC.D4.SY.J1.A1), which stays as it was apart from
Step 4f's ending of sessions (AGENTS.md 3.1), as RateLimitedIssueApiKey wraps IssueApiKey.

Delete this file, its bindings, and the one line in the HTTP route and the CLI command that ask for
it, and an admin setting a password is the original again.
"""

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.user_tx_storage import UserTxStorage
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.commands.set_user_password import SetUserPassword, SetUserPasswordRequest
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.events.password_changed import PasswordChangedEvent
from app.base.core.common.ports.event_dispatcher import EventDispatcher


class NotifyingSetUserPassword:
    """
    SetUserPassword, then an email to the account's owner once it has succeeded.

    1. The original runs as it always has; a refusal (not an admin, the wrong level, no such user,
       a weak password) passes straight through, and no email goes out, because nothing changed.
    2. Once it has succeeded, the account is read back for its username and email, and
       PasswordChangedEvent is staged and committed in a transaction of its own, then dispatched.
       The owner is emailed, never the admin. A crash between the original's commit and this one
       loses only the email: the accepted gap of Decision 71.
    """

    def __init__(
        self,
        set_user_password: SetUserPassword,
        user_tx_storage: UserTxStorage,
        utc_timer: UtcTimer,
        transaction_manager: TransactionManager,
        event_dispatcher: EventDispatcher,
    ) -> None:
        self._set_user_password = set_user_password
        self._user_tx_storage = user_tx_storage
        self._utc_timer = utc_timer
        self._transaction_manager = transaction_manager
        self._event_dispatcher = event_dispatcher

    async def execute(self, request: SetUserPasswordRequest) -> None:
        await self._set_user_password.execute(request)

        user = await self._user_tx_storage.get_by_id(UserId(request.user_id))
        # The original just set this account's password, so it exists; if it were deleted in the
        # moment between, there would be nobody to email.
        if user is None:
            return

        events: list[DomainEvent] = [
            PasswordChangedEvent(
                occurred_at=self._utc_timer.now.value,
                user_id=user.id_,
                username=user.username.value,
                email=user.email.value,
            ),
        ]
        await self._event_dispatcher.stage(events)
        await self._transaction_manager.commit()
        await self._event_dispatcher.dispatch(events)
