from dataclasses import dataclass
from typing import TypedDict
from uuid import UUID

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.common.ports.file_storage import FileStorage
from app.modules.organizations.core.commands.organization_image_response import (
    OrganizationImageResponse,
    organization_image_response,
)
from app.modules.organizations.core.commands.ports.organization_repository import OrganizationRepository
from app.modules.organizations.core.common.authorization.current_organization_service import CurrentOrganizationService
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_image import OrganizationImageId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole


@dataclass(frozen=True, slots=True, kw_only=True)
class ReorderOrganizationImagesRequest:
    organization_id: UUID
    image_ids: list[UUID]  # every image's id, once each, in the new order


class ReorderOrganizationImagesResponse(TypedDict):
    # The whole `images` list, in its new order (docs/plans/12-file-storage.md, "What the API returns").
    images: list[OrganizationImageResponse]


class ReorderOrganizationImages:
    """
    Puts an organization's images in a new order (docs/plans/12-file-storage.md, Step 8;
    FIL.D2.OM.J1.A3). The first becomes the logo (Decision 4).

    - Needs ADMIN (403 for a MEMBER, 404 for a non-member).
    - The organization's row is locked, so an upload or a delete at the same moment can't change the
      list between the check and the commit.
    - The list must name every image exactly once (400 otherwise), and nothing changes then.
    """

    def __init__(
        self,
        current_organization_service: CurrentOrganizationService,
        organization_repository: OrganizationRepository,
        file_storage: FileStorage,
        transaction_manager: TransactionManager,
    ) -> None:
        self._current_organization_service = current_organization_service
        self._organization_repository = organization_repository
        self._file_storage = file_storage
        self._transaction_manager = transaction_manager

    async def execute(self, request: ReorderOrganizationImagesRequest) -> ReorderOrganizationImagesResponse:
        organization_id = OrganizationId(request.organization_id)
        await self._current_organization_service.require_role(organization_id, OrganizationRole.ADMIN)

        organization = await self._organization_repository.get_by_id(organization_id, for_update=True)
        if organization is None:
            raise OrganizationNotFoundError

        # The organization checks the list (ImageOrderError, 400) before changing anything.
        organization.reorder_images([OrganizationImageId(image_id) for image_id in request.image_ids])
        await self._transaction_manager.commit()

        images = [organization_image_response(organization, image, self._file_storage) for image in organization.images]
        return ReorderOrganizationImagesResponse(images=images)
