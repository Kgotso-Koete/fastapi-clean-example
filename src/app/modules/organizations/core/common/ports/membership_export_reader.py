"""
The read behind a user's data export (docs/plans/17-security.md, Steps 5b-2 and 5b-5; Decision 76;
SEC.D5.US.J1.A1).

A port of its own in core/common, rather than a method on OrganizationReader in core/queries,
because the emailed export's event handler reads through it too, and the CQRS contract "common
must not import queries" keeps a handler in core/common/events/handlers/ from importing a query
port. SqlaOrganizationReader implements both.
"""

from abc import abstractmethod
from datetime import datetime
from typing import Protocol, TypedDict
from uuid import UUID

from app.base.core.common.entities.types_ import UserId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole


class MembershipExportQm(TypedDict):
    # One row of a user's data export: every membership row of theirs, whatever its state,
    # because the export holds everything kept about them. Accepted: accepted_at set, expires_at
    # None. Pending or expired: the reverse.
    membership_id: UUID
    organization_id: UUID
    organization_name: str
    role: OrganizationRole
    # None once the inviter's account is deleted (Step 5a). On the creator's own row, the creator.
    invited_by_username: str | None
    created_at: datetime  # when the invitation was sent, or the organization created
    accepted_at: datetime | None
    expires_at: datetime | None


class MembershipExportReader(Protocol):
    """
    Read-only, and performs NO authorization of its own: the download's query reads the
    logged-in caller's rows, and the email handler the rows of the user its event names.
    """

    @abstractmethod
    async def list_memberships_for_export(
        self,
        user_id: UserId,
        *,
        limit: int,
        offset: int,
    ) -> list[MembershipExportQm]:
        """One page of EVERY membership row of this user's (accepted, pending
        or expired), oldest first: at most `limit` rows, after skipping
        `offset`. No total and no sorting choice: the export reads page after
        page until a short one.

        Plain numbers, not OffsetPaginationParams: that lives in base's
        core/queries, which core/common may not import, and these numbers
        come from the code, never from a request, so they need no checking."""
        ...
