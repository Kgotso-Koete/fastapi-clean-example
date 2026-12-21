import logging

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.modules.organizations.core.common.events.membership_export_requested import MembershipExportRequestedEvent

logger = logging.getLogger(__name__)


class RequestMembershipExportEmail:
    """
    - Open to any authenticated caller.
    - Emails the caller their memberships export (every membership row of
      theirs, accepted, pending or expired) as a CSV attachment, to their
      account's own address (POPIA s23).
    - Answers at once: the file is built and sent in the background.
    """

    # docs/plans/17-security.md, Step 5b-5 (Decisions 72, 73 and 75). This only records the
    # request as an event, so the route can answer 202 straight away. EmailMembershipExport builds
    # the CSV and sends it: in the Celery worker when CELERY_ENABLED=true, inline otherwise.

    def __init__(
        self,
        current_user_service: CurrentUserService,
        utc_timer: UtcTimer,
        transaction_manager: TransactionManager,
        event_dispatcher: EventDispatcher,
    ) -> None:
        self._current_user_service = current_user_service
        self._utc_timer = utc_timer
        self._transaction_manager = transaction_manager
        self._event_dispatcher = event_dispatcher

    async def execute(self) -> None:
        logger.info("Request membership export email: started.")

        current_user = await self._current_user_service.get_current_user()
        # Typed as the port takes it: a list of any DomainEvent.
        events: list[DomainEvent] = [
            MembershipExportRequestedEvent(
                occurred_at=self._utc_timer.now.value,
                user_id=current_user.id_,
                email=current_user.email.value,
            )
        ]
        # Staged BEFORE the commit, so with Celery on the event's outbox row is saved by it;
        # dispatched after, like every other event.
        await self._event_dispatcher.stage(events)
        await self._transaction_manager.commit()
        await self._event_dispatcher.dispatch(events)

        # Who asked for a copy of their data, and when (SEC.D5.US.J1.A1; Decision 78): the id,
        # never the email address, which the log needn't hold.
        logger.info("Request membership export email: done, for user %s.", current_user.id_)
