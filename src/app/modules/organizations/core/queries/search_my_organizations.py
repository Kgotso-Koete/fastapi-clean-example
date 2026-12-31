import logging
from dataclasses import dataclass

from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.ports.file_links import FileLinks
from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.modules.organizations.core.queries.organization_images import with_images
from app.modules.organizations.core.queries.ports.organization_reader import ListMyOrganizationsQm, OrganizationReader
from app.modules.organizations.core.queries.ports.organization_search import OrganizationSearch

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchMyOrganizationsRequest:
    text: str
    limit: int
    offset: int


class SearchMyOrganizations:
    """
    - Open to any authenticated caller.
    - Finds the organizations the caller has an ACCEPTED membership in by the first letters of the
      words in their name or description, a name match first.
    - User-scoped, like ListMyOrganizations: scoped to the caller's id by construction, so no
      organization-scoped role check is needed, and no other organization can be found.
    - Each organization found carries its images, the first being its logo.
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        organization_search: OrganizationSearch,
        organization_reader: OrganizationReader,
        file_links: FileLinks,
    ) -> None:
        self._current_user_service = current_user_service
        self._organization_search = organization_search
        # Only for the images of the organizations found (docs/plans/12-file-storage.md, Decision
        # 38): neither search backend reads them, so Elasticsearch never stores them.
        self._organization_reader = organization_reader
        self._file_links = file_links

    async def execute(self, request: SearchMyOrganizationsRequest) -> ListMyOrganizationsQm:
        logger.info("Search my organizations: started.")

        current_user = await self._current_user_service.get_current_user()
        # Raises BusinessTypeError (400) for text that breaks the search box's rules.
        query = SearchQuery(request.text)
        organizations = await self._organization_search.search_for_user(
            current_user.id_,
            query,
            pagination=OffsetPaginationParams(limit=request.limit, offset=request.offset),
        )

        logger.info("Search my organizations: done.")
        # The images of the organizations found, in one more read (Decision 38).
        return await with_images(organizations, self._organization_reader, self._file_links)
