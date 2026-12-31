from dataclasses import dataclass
from uuid import UUID

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.common.ports.file_storage import FileStorage
from app.modules.organizations.core.commands.ports.organization_repository import OrganizationRepository
from app.modules.organizations.core.common.authorization.current_organization_service import CurrentOrganizationService
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_image import OrganizationImageId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole


@dataclass(frozen=True, slots=True, kw_only=True)
class DeleteOrganizationImageRequest:
    organization_id: UUID
    image_id: UUID


class DeleteOrganizationImage:
    """
    Deletes one of an organization's images (docs/plans/12-file-storage.md, Step 8; FIL.D2.OM.J1.A4).
    The images after it move up, so deleting the logo makes the next image the logo (Decision 4).

    - Needs ADMIN (403 for a MEMBER, 404 for a non-member).
    - The organization's row is locked while its list changes.
    - An image not in this organization's list, another organization's included, is 404.
    - The change is committed, then the file deleted (Decision 17): a crash in between leaves a file
      nothing links to, never a row pointing at a missing file.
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

    async def execute(self, request: DeleteOrganizationImageRequest) -> None:
        organization_id = OrganizationId(request.organization_id)
        await self._current_organization_service.require_role(organization_id, OrganizationRole.ADMIN)

        organization = await self._organization_repository.get_by_id(organization_id, for_update=True)
        if organization is None:
            raise OrganizationNotFoundError

        image = organization.remove_image(OrganizationImageId(request.image_id))
        await self._transaction_manager.commit()
        await self._file_storage.delete(image.stored_file.storage_key)
