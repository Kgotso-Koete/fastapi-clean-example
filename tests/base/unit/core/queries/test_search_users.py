from collections.abc import Callable

import pytest

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.entities.user import User
from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.ports.user_reader import ListUsersQm
from app.base.core.queries.ports.user_search import UserSearch
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.core.queries.search_users import SearchUsers, SearchUsersRequest
from tests.base.unit.core.common.authorization.factories import (
    create_current_user_service,
    make_admin,
    make_super_admin,
    make_user,
)

# Finding accounts as I type (docs/plans/user-stories/11-search-user-stories.md).
pytestmark = pytest.mark.story("SCH.D2.AD.J1.A1")

# SearchUsers (docs/plans/11-search.md, Step 4): the same authorization as ListUsers, since
# searching every account, email addresses included, is an admin's power. The check comes before
# the search text is even looked at, so a USER gets 403 whatever they typed. The text becomes a
# SearchQuery here, in the use case, as every value object does; the port gets the words.


class FakeUserSearch(UserSearch):
    def __init__(self, result: ListUsersQm | None = None) -> None:
        self.calls: list[tuple[SearchQuery, OffsetPaginationParams]] = []
        self._result = result if result is not None else ListUsersQm(users=[], total=0, limit=20, offset=0)

    async def search_users(self, query: SearchQuery, *, pagination: OffsetPaginationParams) -> ListUsersQm:
        self.calls.append((query, pagination))
        return self._result


def _make_sut(caller: User, user_search: UserSearch) -> SearchUsers:
    return SearchUsers(current_user_service=create_current_user_service(caller), user_search=user_search)


@pytest.mark.parametrize("make_caller", [make_admin, make_super_admin])
async def test_an_admin_searches_with_the_words_and_page_asked_for(make_caller: Callable[[], User]) -> None:
    user_search = FakeUserSearch()
    sut = _make_sut(make_caller(), user_search)

    await sut.execute(SearchUsersRequest(text="Tony-Stark", limit=5, offset=10))

    assert len(user_search.calls) == 1
    query, pagination = user_search.calls[0]
    assert query.words == ("tony", "stark")
    assert (pagination.limit, pagination.offset) == (5, 10)


async def test_returns_the_search_result_unchanged() -> None:
    expected = ListUsersQm(users=[], total=7, limit=20, offset=0)
    sut = _make_sut(make_admin(), FakeUserSearch(result=expected))

    result = await sut.execute(SearchUsersRequest(text="xmen", limit=20, offset=0))

    assert result == expected


@pytest.mark.parametrize("text", ["tony", "a"])
async def test_a_user_is_refused_before_the_search_text_is_looked_at(text: str) -> None:
    # "a" breaks SearchQuery's rules, yet a USER still gets AuthorizationError (403), not
    # BusinessTypeError (400): the answer never depends on what they typed.
    user_search = FakeUserSearch()
    sut = _make_sut(make_user(), user_search)

    with pytest.raises(AuthorizationError):
        await sut.execute(SearchUsersRequest(text=text, limit=20, offset=0))

    assert user_search.calls == []


async def test_an_admins_text_that_breaks_the_search_rules_is_refused_without_searching() -> None:
    user_search = FakeUserSearch()
    sut = _make_sut(make_admin(), user_search)

    with pytest.raises(BusinessTypeError):
        await sut.execute(SearchUsersRequest(text="a", limit=20, offset=0))

    assert user_search.calls == []
