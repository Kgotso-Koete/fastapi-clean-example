from uuid import uuid4

import pytest

from app.base.core.common.entities.user import User
from app.base.core.queries.query_support.sorting import SortingOrder
from app.modules.organizations.core.queries.list_my_organizations import (
    ListMyOrganizations,
    ListMyOrganizationsRequest,
    OrganizationSortingField,
)
from app.modules.organizations.core.queries.ports.organization_reader import ListMyOrganizationsQm
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_user
from tests.modules.organizations.unit.core.queries.organization_factories import (
    FakeFileLinks,
    FakeOrganizationReader,
    found_organization,
    shown_image,
    stored_image,
)

# The user story these tests prove (docs/plans/user-stories/9-organizations-user-stories.md),
# counted per story by tests/conftest.py.
pytestmark = pytest.mark.story("ORG.D1.OM.J1.A1")

# ListMyOrganizations (docs/plans/9-organizations.md, Step 8): the
# organizations the caller has an ACCEPTED membership in. User-scoped, like
# ListApiKeys: no organization-scoped authorization at all, because "which
# organizations am I in" depends only on who is asking.


def _request(
    *,
    limit: int = 20,
    offset: int = 0,
    sorting_field: OrganizationSortingField = OrganizationSortingField.CREATED_AT,
    sorting_order: SortingOrder = SortingOrder.DESC,
) -> ListMyOrganizationsRequest:
    return ListMyOrganizationsRequest(
        limit=limit,
        offset=offset,
        sorting_field=sorting_field,
        sorting_order=sorting_order,
    )


def _sut(reader: FakeOrganizationReader, caller: User | None = None) -> ListMyOrganizations:
    return ListMyOrganizations(
        current_user_service=create_current_user_service(caller or create_user()),
        organization_reader=reader,
        file_links=FakeFileLinks(),
    )


@pytest.mark.asyncio
async def test_asks_the_reader_for_the_current_users_organizations_only() -> None:
    user = create_user()
    reader = FakeOrganizationReader()
    sut = _sut(reader, user)

    await sut.execute(_request())

    assert [call[0] for call in reader.list_for_user_calls] == [user.id_]


@pytest.mark.asyncio
async def test_pagination_and_sorting_reach_the_reader_unchanged() -> None:
    reader = FakeOrganizationReader()
    sut = _sut(reader)

    await sut.execute(
        _request(limit=5, offset=10, sorting_field=OrganizationSortingField.NAME, sorting_order=SortingOrder.ASC)
    )

    _, pagination, sorting = reader.list_for_user_calls[0]
    assert (pagination.limit, pagination.offset) == (5, 10)
    assert (sorting.field, sorting.order) == (OrganizationSortingField.NAME, SortingOrder.ASC)


@pytest.mark.asyncio
async def test_returns_the_readers_result_unchanged() -> None:
    expected = ListMyOrganizationsQm(organizations=[], total=4, limit=20, offset=0)
    reader = FakeOrganizationReader(organizations=expected)

    assert await _sut(reader).execute(_request()) == expected


@pytest.mark.asyncio
@pytest.mark.story("FIL.D2.OM.J1.A2")
async def test_each_organization_shows_its_images_in_order_with_their_links() -> None:
    # docs/plans/12-file-storage.md, Decision 38: the reader finds the page, then one images_for
    # read for the whole page; each storage key becomes a link, and the key itself is never shown.
    avengers_id, x_men_id = uuid4(), uuid4()
    blue, green = stored_image(avengers_id, "blue", 0), stored_image(avengers_id, "green", 1)
    reader = FakeOrganizationReader(
        organizations=ListMyOrganizationsQm(
            organizations=[found_organization(avengers_id, "Avengers"), found_organization(x_men_id, "X-Men")],
            total=2,
            limit=20,
            offset=0,
        ),
        images={avengers_id: [blue, green]},
    )

    result = await _sut(reader).execute(_request())

    assert reader.images_for_calls == [[avengers_id, x_men_id]]
    assert result["organizations"][0] == {
        **found_organization(avengers_id, "Avengers"),
        "images": [shown_image(blue), shown_image(green)],
    }
    # An organization without images shows an empty list, never a missing field.
    assert result["organizations"][1]["images"] == []
    assert (result["total"], result["limit"], result["offset"]) == (2, 20, 0)
