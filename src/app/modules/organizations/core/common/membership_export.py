"""
Organizations' part of a user's data export, as rows of CSV cells (docs/plans/17-security.md,
Steps 5b-2 and 5b-5; Decisions 72 and 76; SEC.D5.US.J1.A1, POPIA s23).

Shared by both deliveries, so the download (ExportMyMemberships) and the email
(EmailMembershipExport) send the same file: the columns, and the rows read one page at a time so
a big export never sits whole in memory. In core/common, which queries and event handlers may
both import. Turning the rows into CSV text is base's csv_export.py.
"""

from collections.abc import AsyncIterator
from typing import Final

from app.base.core.common.entities.types_ import UserId
from app.modules.organizations.core.common.ports.membership_export_reader import (
    MembershipExportQm,
    MembershipExportReader,
)

# How many rows each read fetches. Big enough that a typical user's export is one read, small
# enough that one page never holds much memory however many rows there are.
EXPORT_PAGE_SIZE: Final[int] = 500

# The name the file is saved as, by the download and in the email. Fixed by the code, never taken
# from a request.
EXPORT_FILENAME: Final[str] = "memberships.csv"

# The export's columns, in order: the CSV's header line, and the order of every row's cells.
# invited_at is the row's created_at: when the invitation was sent (or, on the creator's own
# row, when they created the organization; that row names the creator as its inviter).
MEMBERSHIP_EXPORT_HEADER: Final[tuple[str, ...]] = (
    "membership_id",
    "organization_id",
    "organization_name",
    "role",
    "invited_by_username",
    "invited_at",
    "accepted_at",
    "expires_at",
)

type ExportRow = tuple[object, ...]


def _cells(row: MembershipExportQm) -> ExportRow:
    # In MEMBERSHIP_EXPORT_HEADER's order. The role as its stored value ("member"), the word a
    # user sees everywhere else; None and dates are left for the CSV writer to format.
    return (
        row["membership_id"],
        row["organization_id"],
        row["organization_name"],
        row["role"].value,
        row["invited_by_username"],
        row["created_at"],
        row["accepted_at"],
        row["expires_at"],
    )


async def membership_export_pages(reader: MembershipExportReader, user_id: UserId) -> AsyncIterator[list[ExportRow]]:
    """
    This user's rows, one page of cells at a time. Page after page until a short one: a short
    (or empty) page means there are no more rows. An empty read is never handed on, so a user
    with no rows gets no pages, and the CSV is its header line alone.
    """
    offset = 0
    while True:
        rows = await reader.list_memberships_for_export(user_id, limit=EXPORT_PAGE_SIZE, offset=offset)
        if rows:
            yield [_cells(row) for row in rows]
        if len(rows) < EXPORT_PAGE_SIZE:
            return
        offset += EXPORT_PAGE_SIZE
