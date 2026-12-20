from datetime import UTC, datetime
from uuid import uuid4

from app.base.core.common.entities.types_ import UserId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.common.ports.membership_export_reader import (
    MembershipExportQm,
    MembershipExportReader,
)

# Shared by the tests of a user's data export (docs/plans/17-security.md, Steps 5b-2 and 5b-5):
# the download's query, the paging both deliveries share, and the email handler.


def export_row(
    *,
    organization_name: str = "Avengers",
    invited_by_username: str | None = "tony-stark",
) -> MembershipExportQm:
    """One membership row as the reader returns it: an accepted MEMBER, unless a test says otherwise."""
    return MembershipExportQm(
        membership_id=uuid4(),
        organization_id=uuid4(),
        organization_name=organization_name,
        role=OrganizationRole.MEMBER,
        invited_by_username=invited_by_username,
        created_at=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        accepted_at=datetime(2026, 1, 3, tzinfo=UTC),
        expires_at=None,
    )


class FakeMembershipExportReader(MembershipExportReader):
    """Hands out its rows one page at a time, like the real reader, and records every call, so a
    test can prove WHOSE rows were asked for and which pages."""

    def __init__(self, rows: list[MembershipExportQm] | None = None) -> None:
        self._rows = rows or []
        # (user id, limit, offset) per read.
        self.calls: list[tuple[UserId, int, int]] = []

    async def list_memberships_for_export(
        self,
        user_id: UserId,
        *,
        limit: int,
        offset: int,
    ) -> list[MembershipExportQm]:
        self.calls.append((user_id, limit, offset))
        return self._rows[offset : offset + limit]
