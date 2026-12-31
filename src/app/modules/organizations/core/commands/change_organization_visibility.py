import logging
from dataclasses import dataclass
from typing import TypedDict
from uuid import UUID

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.common.value_objects.visibility import Visibility
from app.modules.organizations.core.commands.ports.organization_repository import OrganizationRepository
from app.modules.organizations.core.common.authorization.current_organization_service import CurrentOrganizationService
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class ChangeOrganizationVisibilityRequest:
    organization_id: UUID
    visibility: Visibility


class ChangeOrganizationVisibilityResponse(TypedDict):
    id: UUID
    visibility: Visibility


class ChangeOrganizationVisibility:
    """
    - Makes the organization's public profile public, or private again (docs/plans/18-public-profiles.md,
      Step 2; PUB.D1.OM.J1.A1, A2).
    - Needs ADMIN (403 for a MEMBER, 404 for a non-member), the same rule as editing the name,
      description and images, which are what the public profile shows (Decision 6).
    - Setting the value it already has is accepted and changes nothing: the request says what the
      value should be.
    - Raises no event: nothing listens (Decision 10).
    """

    def __init__(
        self,
        current_organization_service: CurrentOrganizationService,
        organization_repository: OrganizationRepository,
        transaction_manager: TransactionManager,
    ) -> None:
        self._current_organization_service = current_organization_service
        self._organization_repository = organization_repository
        self._transaction_manager = transaction_manager

    async def execute(self, request: ChangeOrganizationVisibilityRequest) -> ChangeOrganizationVisibilityResponse:
        logger.info("Change organization visibility: started.")
        organization_id = OrganizationId(request.organization_id)

        # 1. ADMIN at least; a non-member gets 404 before any lookup.
        await self._current_organization_service.require_role(organization_id, OrganizationRole.ADMIN)

        # 2. require_role() just proved it exists, so None here means it was deleted concurrently:
        #    still a plain 404, never a crash (as in UpdateOrganization).
        organization = await self._organization_repository.get_by_id(organization_id)
        if organization is None:
            raise OrganizationNotFoundError

        # 3. The tracked entity's change is persisted by the commit.
        organization.visibility = request.visibility
        await self._transaction_manager.commit()
        logger.info("Change organization visibility: done, now %s.", organization.visibility.value)
        return ChangeOrganizationVisibilityResponse(id=organization.id_, visibility=organization.visibility)
