import logging
from dataclasses import dataclass

from app.base.core.common.authorization.authorize import authorize
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.authorization.permissions import CanManageRole, RoleManagementContext
from app.base.core.common.entities.types_ import UserRole
from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.ports.user_reader import ListUsersQm
from app.base.core.queries.ports.user_search import UserSearch
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class SearchUsersRequest:
    text: str
    limit: int
    offset: int


class SearchUsers:
    """
    - Open to admins.
    - Finds accounts by the first letters of the words in their username or email address, best
      match first.
    """

    def __init__(
        self,
        current_user_service: CurrentUserService,
        user_search: UserSearch,
    ) -> None:
        self._current_user_service = current_user_service
        self._user_search = user_search

    async def execute(self, request: SearchUsersRequest) -> ListUsersQm:
        logger.info("Search users: started.")

        # The same check as ListUsers (docs/plans/11-search.md, "Who may search what"): searching
        # every account, email addresses included, is an admin's power. It comes before the text
        # is looked at, so a USER gets 403 whatever they typed (SCH.D2.AD.J1.A1).
        current_user = await self._current_user_service.get_current_user()
        authorize(
            CanManageRole(),
            context=RoleManagementContext(
                subject=current_user,
                target_role=UserRole.USER,
            ),
        )
        # Raises BusinessTypeError (400) for text that breaks the search box's rules.
        query = SearchQuery(request.text)
        pagination = OffsetPaginationParams(
            limit=request.limit,
            offset=request.offset,
        )
        users = await self._user_search.search_users(query, pagination=pagination)

        logger.info("Search users: done.")
        return users
