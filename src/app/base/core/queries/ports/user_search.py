from abc import abstractmethod
from typing import Protocol

from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.ports.user_reader import ListUsersQm
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams


class UserSearch(Protocol):
    """
    Finds accounts by the first letters of the words in their username or email address
    (docs/plans/11-search.md; SCH.D2.AD.J1.A1).

    Returns the users list's own query model, so a search can never show a field, or an account,
    the list doesn't. Names no database or search engine: the Postgres adapter is the default, and
    an Elasticsearch adapter can stand behind the same port. Performs NO authorization of its own,
    like UserReader: who may search is the query use case's job.
    """

    @abstractmethod
    async def search_users(self, query: SearchQuery, *, pagination: OffsetPaginationParams) -> ListUsersQm:
        """Matching accounts, best match first, then by id."""
        ...
