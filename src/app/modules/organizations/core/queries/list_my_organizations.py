import logging
from dataclasses import dataclass
from enum import StrEnum

from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.ports.file_links import FileLinks
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.core.queries.query_support.sorting import SortingOrder, SortingParams
from app.modules.organizations.core.queries.organization_images import with_images
from app.modules.organizations.core.queries.ports.organization_reader import ListMyOrganizationsQm, OrganizationReader

logger = logging.getLogger(__name__)


class OrganizationSortingField(StrEnum):
    CREATED_AT = "created_at"
    NAME = "name"


@dataclass(frozen=True, slots=True, kw_only=True)
class ListMyOrganizationsRequest:
    limit: int
    offset: int
    sorting_field: OrganizationSortingField
    sorting_order: SortingOrder


class ListMyOrganizations:
    """
    - Open to any authenticated caller.
    - Lists the organizations the caller has an ACCEPTED membership in, with
      their own role and each organization's member count.
    - User-scoped, like ListApiKeys: scoped to the caller's id by
      construction, so no organization-scoped role check is needed.
    - Each organization carries its images, the first being its logo.
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        organization_reader: OrganizationReader,
        file_links: FileLinks,
    ) -> None:
        self._current_user_service = current_user_service
        self._organization_reader = organization_reader
        # The images' links (docs/plans/12-file-storage.md, Decision 34): read-only, so the public
        # API's twin of this list can show them without any power over the files.
        self._file_links = file_links

    async def execute(self, request: ListMyOrganizationsRequest) -> ListMyOrganizationsQm:
        logger.info("List my organizations: started.")

        current_user = await self._current_user_service.get_current_user()
        organizations = await self._organization_reader.list_for_user(
            current_user.id_,
            pagination=OffsetPaginationParams(limit=request.limit, offset=request.offset),
            sorting=SortingParams(field=request.sorting_field, order=request.sorting_order),
        )

        logger.info("List my organizations: done.")
        # The page's images in one more read (docs/plans/12-file-storage.md, Decision 38).
        return await with_images(organizations, self._organization_reader, self._file_links)
