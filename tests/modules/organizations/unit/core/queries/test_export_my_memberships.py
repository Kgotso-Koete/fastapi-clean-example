import logging

import pytest

from app.base.core.common.entities.user import User
from app.modules.organizations.core.queries.export_my_memberships import ExportMyMemberships
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_user
from tests.modules.organizations.unit.core.common.membership_export_factories import (
    FakeMembershipExportReader,
    export_row,
)

# The user story these tests prove (docs/plans/user-stories/17-security-user-stories.md):
# "I want to download my data", counted per story by tests/conftest.py.
pytestmark = pytest.mark.story("SEC.D5.US.J1.A1")

# ExportMyMemberships (docs/plans/17-security.md, Step 5b-2): the download's use case. It checks
# who is asking, then hands back that caller's pages; the paging and the columns are
# membership_export_pages's, tested in tests/modules/organizations/unit/core/common/.


def _sut(reader: FakeMembershipExportReader, caller: User) -> ExportMyMemberships:
    return ExportMyMemberships(
        current_user_service=create_current_user_service(caller),
        membership_export_reader=reader,
    )


async def test_hands_back_the_current_users_rows_only() -> None:
    caller = create_user()
    reader = FakeMembershipExportReader([export_row(), export_row()])

    pages = await _sut(reader, caller).execute()
    rows = [row async for page in pages for row in page]

    assert len(rows) == 2
    assert {call[0] for call in reader.calls} == {caller.id_}


async def test_each_download_is_logged_with_the_callers_user_id(caplog: pytest.LogCaptureFixture) -> None:
    # SEC.D5.US.J1.A1: "Each download and each emailed export is logged with my user id", so an
    # operator can tell who took a copy of what, and when (Decision 78).
    caller = create_user()

    with caplog.at_level(logging.INFO):
        await _sut(FakeMembershipExportReader([]), caller).execute()

    assert str(caller.id_) in caplog.text


async def test_nothing_is_read_before_the_pages_are() -> None:
    # execute() only checks the caller; the reads happen as the download is sent, page by page.
    reader = FakeMembershipExportReader([export_row()])

    await _sut(reader, create_user()).execute()

    assert reader.calls == []
