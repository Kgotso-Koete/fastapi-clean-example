from abc import abstractmethod
from collections.abc import Sequence
from datetime import datetime
from typing import Protocol, TypedDict
from uuid import UUID

from app.base.core.common.entities.types_ import UserId
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.core.queries.query_support.sorting import SortingParams
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole


class OrganizationImageQm(TypedDict):
    # One of the organization's images as the answer shows it (docs/plans/12-file-storage.md,
    # "What the API returns"): never its storage key, but its link (Decision 9).
    id: UUID
    url: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    position: int  # 0 is the logo (Decision 4)
    created_at: datetime


class OrganizationQm(TypedDict):
    id: UUID
    name: str
    description: str  # mandatory: every organization explains itself
    role: OrganizationRole  # the CALLER's role in this organization
    member_count: int  # accepted memberships only -- see the plan's "Member count" note
    created_at: datetime
    # In position order, [] when it has none (docs/plans/12-file-storage.md, Decision 26). The
    # readers and search adapters leave it empty; the query use cases fill it from images_for
    # (Decision 38).
    images: list[OrganizationImageQm]


class ListMyOrganizationsQm(TypedDict):
    organizations: list[OrganizationQm]
    total: int
    limit: int
    offset: int


class OrganizationMemberQm(TypedDict):
    # username is deliberately the ONLY personal detail here -- every member
    # of an organization can list its members, so email/phone never belong
    # in this row.
    membership_id: UUID
    username: str
    role: OrganizationRole
    accepted_at: datetime | None  # None = a still-pending invitation
    # When a pending invitation lapses (None for a real member), so admins can
    # see which invitations have expired and need re-sending.
    expires_at: datetime | None
    created_at: datetime


class ListOrganizationMembersQm(TypedDict):
    members: list[OrganizationMemberQm]
    # member_count counts accepted MEMBERS; total counts the listed ROWS,
    # which include pending invitations -- the two differ on purpose.
    member_count: int
    total: int
    limit: int
    offset: int


class InvitationQm(TypedDict):
    # membership_id + organization_id are exactly what the accept route
    # (/organizations/{organization_id}/members/{membership_id}/accept/) needs.
    membership_id: UUID
    organization_id: UUID
    organization_name: str
    # The invitee isn't a member yet, so this is where they learn what the
    # organization is before deciding to accept.
    organization_description: str
    role: OrganizationRole  # the role being offered
    # None once the inviter's account is deleted (docs/plans/17-security.md, Step 5a).
    invited_by_username: str | None
    created_at: datetime
    expires_at: datetime  # the invitee's deadline to accept


class ListMyInvitationsQm(TypedDict):
    invitations: list[InvitationQm]
    total: int
    limit: int
    offset: int


class StoredOrganizationImageQm(TypedDict):
    """
    One of an organization's images as stored (docs/plans/12-file-storage.md, Decision 38), for the
    query use cases only: they turn `storage_key` into the image's link through FileLinks, and never
    send the key itself (Decision 9).
    """

    id: UUID
    storage_key: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    position: int  # 0 is the logo (Decision 4)
    created_at: datetime


class OrganizationReader(Protocol):
    """
    Read-only, and performs NO authorization of its own -- who may call
    each query is enforced by the query use cases, exactly like
    ApiKeyReader leaves ownership checks to GetApiKeyUsageStats.
    """

    @abstractmethod
    async def list_for_user(
        self,
        user_id: UserId,
        *,
        pagination: OffsetPaginationParams,
        sorting: SortingParams,
    ) -> ListMyOrganizationsQm:
        """The organizations this user has an ACCEPTED membership in."""
        ...

    @abstractmethod
    async def list_members(
        self,
        organization_id: OrganizationId,
        *,
        pagination: OffsetPaginationParams,
        sorting: SortingParams,
    ) -> ListOrganizationMembersQm:
        """Every membership row of this organization, accepted AND pending."""
        ...

    @abstractmethod
    async def list_invitations_for_user(
        self,
        user_id: UserId,
        *,
        pagination: OffsetPaginationParams,
        sorting: SortingParams,
    ) -> ListMyInvitationsQm:
        """This user's own PENDING, UNEXPIRED invitations, across every
        organization -- an expired one can no longer be accepted."""
        ...

    @abstractmethod
    async def images_for(self, organization_ids: Sequence[UUID]) -> dict[UUID, list[StoredOrganizationImageQm]]:
        """The images of these organizations, each list in position order, in one read
        (docs/plans/12-file-storage.md, Decision 38). An organization without images has no
        entry. The caller has already found these organizations for its own caller, so this
        read checks nothing itself."""
        ...
