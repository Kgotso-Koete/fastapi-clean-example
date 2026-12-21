"""
"Your password was changed", wrapped around the original author's ChangePassword
(docs/plans/17-security.md, Step 4h; Decision 71; SEC.D4.SY.J1.A1), which stays exactly as it was
(AGENTS.md 3.1), as RateLimitedLogIn wraps LogIn (Decision 31).

Delete this file, its binding, and the one line in the change-password route that asks for it, and
changing a password is the original again.
"""

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.events.password_changed import PasswordChangedEvent
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.outbound.auth_ctx.handlers.change_password import ChangePassword, ChangePasswordRequest


class NotifyingChangePassword:
    """
    ChangePassword, then an email to the owner once it has succeeded.

    1. Who is changing their password is read first: the original logs every session out as its
       last step, after which the request no longer knows who it was.
    2. The original runs as it always has; a refusal (a wrong current password, a weak new one)
       passes straight through, and no email goes out, because nothing changed.
    3. Once it has succeeded, PasswordChangedEvent is staged and committed in a transaction of its
       own, then dispatched. A crash between the original's commit and this one loses only the
       email: the accepted gap of Decision 71.
    """

    def __init__(
        self,
        change_password: ChangePassword,
        current_user_service: CurrentUserService,
        utc_timer: UtcTimer,
        transaction_manager: TransactionManager,
        event_dispatcher: EventDispatcher,
    ) -> None:
        self._change_password = change_password
        self._current_user_service = current_user_service
        self._utc_timer = utc_timer
        self._transaction_manager = transaction_manager
        self._event_dispatcher = event_dispatcher

    async def execute(self, request: ChangePasswordRequest) -> None:
        user = await self._current_user_service.get_current_user()

        await self._change_password.execute(request)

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
