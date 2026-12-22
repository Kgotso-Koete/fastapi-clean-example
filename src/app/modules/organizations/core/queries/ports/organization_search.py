from abc import abstractmethod
from typing import Protocol

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.modules.organizations.core.queries.ports.organization_reader import ListMyOrganizationsQm


class OrganizationSearch(Protocol):
    """
    Finds a user's own organizations by the first letters of the words in their name or
    description (docs/plans/11-search.md; SCH.D3.OM.J1.A1, SCH.D3.OM.J1.A2).

    Scoped to the user's ACCEPTED memberships by construction, like OrganizationReader's
    list_for_user, so no other organization can ever be found: there is no directory of every
    organization. Returns that list's own query model, so a search never shows a field the list
    doesn't. Names no database or search engine.
    """

    @abstractmethod
    async def search_for_user(
        self,
        user_id: UserId,
        query: SearchQuery,
        *,
        pagination: OffsetPaginationParams,
    ) -> ListMyOrganizationsQm:
        """Matching organizations the user is an accepted member of: name matches first, then the
        best match, then by id."""
        ...
