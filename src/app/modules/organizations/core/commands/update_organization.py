import logging
from dataclasses import dataclass
from typing import TypedDict
from uuid import UUID

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.ports.file_links import FileLinks
from app.base.core.common.value_objects.description import Description
from app.modules.organizations.core.commands.organization_image_response import (
    OrganizationImageResponse,
    organization_image_response,
)
from app.modules.organizations.core.commands.ports.organization_repository import OrganizationRepository
from app.modules.organizations.core.common.authorization.current_organization_service import CurrentOrganizationService
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.common.events.organization_updated import OrganizationUpdatedEvent
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateOrganizationRequest:
    organization_id: UUID
    # None means "leave it as it is". Neither can be cleared: both are
    # mandatory, so an empty value fails validation instead.
    name: str | None = None
    description: str | None = None


class UpdateOrganizationResponse(TypedDict):
    id: UUID
    name: str
    description: str
    # In position order, the first being the logo (docs/plans/12-file-storage.md, Decisions 26
    # and 38), so the answer shows the whole organization as every other answer does.
    images: list[OrganizationImageResponse]


class UpdateOrganization:
    """
    - Needs ADMIN (403 for a MEMBER, 404 for a non-member).
    - A partial update: a field left out stays as it is. Neither the name nor
      the description can be cleared.
    - Both values are validated before either changes, so an invalid
      description never leaves a half-applied rename behind.
    """

    def __init__(
        self,
        current_organization_service: CurrentOrganizationService,
        organization_repository: OrganizationRepository,
        transaction_manager: TransactionManager,
        utc_timer: UtcTimer,
        event_dispatcher: EventDispatcher,
        file_links: FileLinks,
    ) -> None:
        self._current_organization_service = current_organization_service
        self._organization_repository = organization_repository
        self._transaction_manager = transaction_manager
        self._utc_timer = utc_timer
        self._event_dispatcher = event_dispatcher
        # The images' links only (Decision 34): an update never touches the files.
        self._file_links = file_links

    async def execute(self, request: UpdateOrganizationRequest) -> UpdateOrganizationResponse:
        logger.info("Update organization: started.")
        organization_id = OrganizationId(request.organization_id)

        # 1. ADMIN at least; a non-member gets 404 before any lookup.
        await self._current_organization_service.require_role(organization_id, OrganizationRole.ADMIN)

        # 2. require_role() just proved it exists, so None here means it was
        #    deleted concurrently -- still a plain 404, never a crash.
        organization = await self._organization_repository.get_by_id(organization_id)
        if organization is None:
            raise OrganizationNotFoundError

        # 3. Validate everything first (BusinessTypeError, 400), then change.
        name = OrganizationName(request.name) if request.name is not None else organization.name
        description = Description(request.description) if request.description is not None else organization.description
        organization.name = name
        organization.description = description

        # 4. Tell the search index (docs/plans/11-search.md, Step 11; Decision 18): staged so its
        #    outbox row commits with the change, dispatched after. Raised on every update, even one
        #    that changed nothing: the handler only re-reads the row, so an extra one is harmless.
        events: list[DomainEvent] = [
            OrganizationUpdatedEvent(occurred_at=self._utc_timer.now.value, organization_id=organization.id_)
        ]
        await self._event_dispatcher.stage(events)

        # 5. The tracked entity's change is persisted by the commit.
        await self._transaction_manager.commit()
        await self._event_dispatcher.dispatch(events)
        logger.info("Update organization: done.")
        return UpdateOrganizationResponse(
            id=organization.id_,
            name=organization.name.value,
            description=organization.description.value,
            # Loaded with the organization in step 2 (Decision 26), so no extra read.
            images=[
                organization_image_response(organization, image, self._file_links) for image in organization.images
            ],
        )
