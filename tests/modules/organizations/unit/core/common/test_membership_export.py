import pytest

from app.base.core.common.entities.types_ import UserId
from app.modules.organizations.core.common.membership_export import (
    EXPORT_PAGE_SIZE,
    MEMBERSHIP_EXPORT_HEADER,
    membership_export_pages,
)
from tests.base.unit.core.common.services.factories import create_user
from tests.modules.organizations.unit.core.common.membership_export_factories import (
    FakeMembershipExportReader,
    export_row,
)

# The user story these tests prove (docs/plans/user-stories/17-security-user-stories.md):
# "I want to download my data", counted per story by tests/conftest.py.
pytestmark = pytest.mark.story("SEC.D5.US.J1.A1")

# membership_export_pages (docs/plans/17-security.md, Steps 5b-2 and 5b-5; Decision 76): a user's
# membership rows as rows of CSV cells, read one page at a time so a big export never sits whole in
# memory. Shared by the download (ExportMyMemberships) and the email (EmailMembershipExport), so
# both send the same file. The CSV text itself is base's job (csv_export.py).


def _user_id() -> UserId:
    return create_user().id_


async def _all_pages(reader: FakeMembershipExportReader, user_id: UserId) -> list[list[tuple[object, ...]]]:
    return [page async for page in membership_export_pages(reader, user_id)]


async def test_asks_the_reader_for_that_users_rows_only() -> None:
    user_id = _user_id()
    reader = FakeMembershipExportReader([export_row()])

    await _all_pages(reader, user_id)

    assert {call[0] for call in reader.calls} == {user_id}


async def test_reads_page_after_page_until_a_short_page() -> None:
    # Two full pages and one row more: three reads, at offsets 0, one page and two pages.
    reader = FakeMembershipExportReader([export_row() for _ in range(2 * EXPORT_PAGE_SIZE + 1)])

    pages = await _all_pages(reader, _user_id())

    assert [len(page) for page in pages] == [EXPORT_PAGE_SIZE, EXPORT_PAGE_SIZE, 1]
    assert [(limit, offset) for _, limit, offset in reader.calls] == [
        (EXPORT_PAGE_SIZE, 0),
        (EXPORT_PAGE_SIZE, EXPORT_PAGE_SIZE),
        (EXPORT_PAGE_SIZE, 2 * EXPORT_PAGE_SIZE),
    ]


async def test_a_full_last_page_is_followed_by_one_empty_read_and_no_empty_page() -> None:
    # Exactly one full page: the reader can't know it was the last, so one more read comes back
    # empty, and that empty read isn't handed on as a page.
    reader = FakeMembershipExportReader([export_row() for _ in range(EXPORT_PAGE_SIZE)])

    pages = await _all_pages(reader, _user_id())

    assert [len(page) for page in pages] == [EXPORT_PAGE_SIZE]
    assert len(reader.calls) == 2


async def test_a_user_with_no_memberships_gets_no_pages() -> None:
    # The CSV is then the header line alone.
    assert await _all_pages(FakeMembershipExportReader([]), _user_id()) == []


async def test_each_row_holds_the_header_columns_in_order() -> None:
    row = export_row(invited_by_username=None)

    [[cells]] = await _all_pages(FakeMembershipExportReader([row]), _user_id())

    assert MEMBERSHIP_EXPORT_HEADER == (
        "membership_id",
        "organization_id",
        "organization_name",
        "role",
        "invited_by_username",
        "invited_at",
        "accepted_at",
        "expires_at",
    )
    # The role is its stored value ("member"), not "OrganizationRole.MEMBER"; a missing inviter
    # stays None (an empty cell); dates stay dates, which the CSV writes in ISO 8601.
    assert cells == (
        row["membership_id"],
        row["organization_id"],
        "Avengers",
        "member",
        None,
        row["created_at"],
        row["accepted_at"],
        None,
    )
