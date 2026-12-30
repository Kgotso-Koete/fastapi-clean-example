from uuid import uuid4

import pytest

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.entities.user import User
from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.search_query import SearchQuery
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.modules.organizations.core.queries.ports.organization_reader import ListMyOrganizationsQm
from app.modules.organizations.core.queries.ports.organization_search import OrganizationSearch
from app.modules.organizations.core.queries.search_my_organizations import (
    SearchMyOrganizations,
    SearchMyOrganizationsRequest,
)
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_user
from tests.modules.organizations.unit.core.queries.organization_factories import (
    FakeFileLinks,
    FakeOrganizationReader,
    found_organization,
    shown_image,
    stored_image,
)

# Finding my organizations as I type, and never anyone else's
# (docs/plans/user-stories/11-search-user-stories.md).
pytestmark = [pytest.mark.story("SCH.D3.OM.J1.A1"), pytest.mark.story("SCH.D3.OM.J1.A2")]

# SearchMyOrganizations (docs/plans/11-search.md, Step 6): ListMyOrganizations narrowed by a search.
# User-scoped by construction: the port is only ever asked about the caller's own id, so no
# organization-scoped role check is needed, and nobody can search anyone else's organizations.


class FakeOrganizationSearch(OrganizationSearch):
    def __init__(self, result: ListMyOrganizationsQm | None = None) -> None:
        self.calls: list[tuple[UserId, SearchQuery, OffsetPaginationParams]] = []
        self._result = (
            result if result is not None else ListMyOrganizationsQm(organizations=[], total=0, limit=20, offset=0)
        )

    async def search_for_user(
        self, user_id: UserId, query: SearchQuery, *, pagination: OffsetPaginationParams
    ) -> ListMyOrganizationsQm:
        self.calls.append((user_id, query, pagination))
        return self._result


def _sut(
    organization_search: FakeOrganizationSearch,
    *,
    caller: User | None = None,
    reader: FakeOrganizationReader | None = None,
) -> SearchMyOrganizations:
    # The reader and the links only add each found organization's images (Decision 38).
    return SearchMyOrganizations(
        current_user_service=create_current_user_service(caller or create_user()),
        organization_search=organization_search,
        organization_reader=reader or FakeOrganizationReader(),
        file_links=FakeFileLinks(),
    )


async def test_searches_only_the_current_users_organizations_with_the_words_and_page_asked_for() -> None:
    caller = create_user()
    organization_search = FakeOrganizationSearch()
    sut = _sut(organization_search, caller=caller)

    await sut.execute(SearchMyOrganizationsRequest(text="Daily Bugle", limit=5, offset=10))

    assert len(organization_search.calls) == 1
    user_id, query, pagination = organization_search.calls[0]
    assert user_id == caller.id_
    assert query.words == ("daily", "bugle")
    assert (pagination.limit, pagination.offset) == (5, 10)


async def test_returns_the_search_result_unchanged() -> None:
    expected = ListMyOrganizationsQm(organizations=[], total=4, limit=20, offset=0)
    sut = _sut(FakeOrganizationSearch(result=expected))

    result = await sut.execute(SearchMyOrganizationsRequest(text="ave", limit=20, offset=0))

    assert result == expected


async def test_text_that_breaks_the_search_rules_is_refused_without_searching() -> None:
    organization_search = FakeOrganizationSearch()
    sut = _sut(organization_search)

    with pytest.raises(BusinessTypeError):
        await sut.execute(SearchMyOrganizationsRequest(text="a", limit=20, offset=0))

    assert organization_search.calls == []


@pytest.mark.story("FIL.D2.OM.J1.A2")
async def test_each_organization_found_shows_its_images_in_order_with_their_links() -> None:
    # docs/plans/12-file-storage.md, Decision 38: whichever backend found them (Postgres or
    # Elasticsearch, neither of which reads images), the use case adds their images in one read.
    avengers_id, x_men_id = uuid4(), uuid4()
    logo = stored_image(x_men_id, "red", 0)
    reader = FakeOrganizationReader(images={x_men_id: [logo]})
    organization_search = FakeOrganizationSearch(
        result=ListMyOrganizationsQm(
            organizations=[found_organization(x_men_id, "X-Men"), found_organization(avengers_id, "Avengers")],
            total=2,
            limit=20,
            offset=0,
        )
    )

    result = await _sut(organization_search, reader=reader).execute(
        SearchMyOrganizationsRequest(text="men", limit=20, offset=0)
    )

    assert reader.images_for_calls == [[x_men_id, avengers_id]]
    assert [organization["images"] for organization in result["organizations"]] == [[shown_image(logo)], []]
