import logging
from dataclasses import dataclass
from datetime import datetime
from typing import TypedDict
from uuid import UUID

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.ports.utc_timer import UtcTimer
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.events.domain_event import DomainEvent
from app.base.core.common.ports.event_dispatcher import EventDispatcher
from app.base.core.common.value_objects.description import Description
from app.modules.organizations.core.commands.organization_image_response import OrganizationImageResponse
from app.modules.organizations.core.commands.ports.organization_repository import OrganizationRepository
from app.modules.organizations.core.common.entities.organization import Organization
from app.modules.organizations.core.common.entities.organization_membership import (
    OrganizationMembership,
    OrganizationRole,
)
from app.modules.organizations.core.common.events.organization_created import OrganizationCreatedEvent
from app.modules.organizations.core.common.factories.organization_id_factory import create_organization_id
from app.modules.organizations.core.common.factories.organization_membership_id_factory import (
    create_organization_membership_id,
)
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateOrganizationRequest:
    name: str
    description: str


class CreateOrganizationResponse(TypedDict):
    id: UUID
    name: str
    description: str
    created_at: datetime
    # Every answer that returns an organization carries its images (docs/plans/12-file-storage.md,
    # Decisions 26 and 38); a new organization has none yet, so this is always [].
    images: list[OrganizationImageResponse]


class CreateOrganization:
    """
    - Open to any authenticated caller.
    - Creates an organization, and makes the caller its OWNER -- an
      already-accepted membership, so the creator needs no self-invite.
    - Both rows are staged before a single commit: one transaction, so an
      organization can never exist without its first owner.
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        organization_repository: OrganizationRepository,
        utc_timer: UtcTimer,
        transaction_manager: TransactionManager,
        event_dispatcher: EventDispatcher,
    ) -> None:
        self._current_user_service = current_user_service
        self._organization_repository = organization_repository
        self._utc_timer = utc_timer
        self._transaction_manager = transaction_manager
        self._event_dispatcher = event_dispatcher

    async def execute(self, request: CreateOrganizationRequest) -> CreateOrganizationResponse:
        logger.info("Create organization: started.")

        # Who is calling first -- an unknown/inactive caller raises
        # AuthorizationError here, before anything else happens.
        current_user = await self._current_user_service.get_current_user()
        # Validated (and trimmed) BEFORE anything is staged -- an invalid
        # name or description raises BusinessTypeError and leaves no
        # partial write.
        name = OrganizationName(request.name)
        description = Description(request.description)
        now = self._utc_timer.now

        organization = Organization(
            id_=create_organization_id(),
            name=name,
            description=description,
            created_by_user_id=current_user.id_,
            created_at=now,
        )
        owner_membership = OrganizationMembership(
            id_=create_organization_membership_id(),
            organization_id=organization.id_,
            user_id=current_user.id_,
            role=OrganizationRole.OWNER,
            # The creator "invites" themselves, and is accepted from the
            # moment the organization exists.
            invited_by_user_id=current_user.id_,
            created_at=now,
            accepted_at=now,
            # Accepted, so it never expires -- stated explicitly, since the
            # entity requires every caller to decide (see its invariant).
            expires_at=None,
        )
        self._organization_repository.add(organization)
        self._organization_repository.add_membership(owner_membership)
        # Tell the search index (docs/plans/11-search.md, Step 11; Decision 18): staged so its
        # outbox row commits with the new rows, dispatched after, like CreateUser.
        events: list[DomainEvent] = [OrganizationCreatedEvent(occurred_at=now.value, organization_id=organization.id_)]
        await self._event_dispatcher.stage(events)
        await self._transaction_manager.commit()
        await self._event_dispatcher.dispatch(events)

        logger.info("Create organization: done.")
        return CreateOrganizationResponse(
            id=organization.id_,
            name=organization.name.value,
            description=organization.description.value,
            created_at=now.value,
            images=[],
        )
