import logging
from dataclasses import dataclass

from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.modules.organizations.core.queries.ports.organization_reader import ListMyOrganizationsQm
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
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        organization_search: OrganizationSearch,
    ) -> None:
        self._current_user_service = current_user_service
        self._organization_search = organization_search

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
        return organizations
