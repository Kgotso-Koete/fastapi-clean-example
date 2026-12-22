import logging
from dataclasses import dataclass
from uuid import UUID

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.modules.organizations.core.commands.ports.organization_repository import OrganizationRepository
from app.modules.organizations.core.common.authorization.current_organization_service import CurrentOrganizationService
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.common.events.organization_deleted import OrganizationDeletedEvent

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteOrganizationRequest:
    organization_id: UUID


class DeleteOrganization:
    """
    - Only an OWNER may delete the organization: an ADMIN or MEMBER gets 403,
      a non-member 404 (via CurrentOrganizationService).
    - Deletes the organization row only. Every membership and invitation goes
      with it through the database's ON DELETE CASCADE.
    - Irreversible: there is no soft delete.
    """

    def __init__(
        self,
        current_organization_service: CurrentOrganizationService,
        organization_repository: OrganizationRepository,
        transaction_manager: TransactionManager,
        utc_timer: UtcTimer,
        event_dispatcher: EventDispatcher,
    ) -> None:
        self._current_organization_service = current_organization_service
        self._organization_repository = organization_repository
        self._transaction_manager = transaction_manager
        self._utc_timer = utc_timer
        self._event_dispatcher = event_dispatcher

    async def execute(self, request: DeleteOrganizationRequest) -> None:
        logger.info("Delete organization: started.")
        organization_id = OrganizationId(request.organization_id)

        # 1. OWNER only. An ADMIN can manage people but not end the
        #    organization; a non-member is told it doesn't exist (404).
        await self._current_organization_service.require_role(organization_id, OrganizationRole.OWNER)

        # 2. require_role() just proved it exists, so None here means it was
        #    deleted concurrently -- still a plain 404, never a crash.
        organization = await self._organization_repository.get_by_id(organization_id)
        if organization is None:
            raise OrganizationNotFoundError

        # 3. Stage the delete, then commit once. The cascade removes the
        #    memberships in the same statement, inside the same transaction.
        await self._organization_repository.delete(organization)
        # Tell the search index (docs/plans/11-search.md, Step 11; Decision 18): staged so its
        # outbox row commits with the delete, dispatched after.
        events: list[DomainEvent] = [
            OrganizationDeletedEvent(occurred_at=self._utc_timer.now.value, organization_id=organization.id_)
        ]
        await self._event_dispatcher.stage(events)
        await self._transaction_manager.commit()
        await self._event_dispatcher.dispatch(events)
        logger.info("Delete organization: done.")
