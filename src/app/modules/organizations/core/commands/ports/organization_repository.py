from abc import abstractmethod
from typing import Protocol

from app.base.core.common.entities.types_ import UserId
from app.modules.organizations.core.common.entities.organization import Organization, OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import (
    OrganizationMembership,
    OrganizationMembershipId,
)


class OrganizationRepository(Protocol):
    """Transactional: commit required."""

    @abstractmethod
    def add(self, organization: Organization) -> None: ...

    @abstractmethod
    async def get_by_id(self, organization_id: OrganizationId, *, for_update: bool = False) -> Organization | None:
        """
        The organization, with its images, or None. `for_update=True` locks its row until the
        commit (SELECT ... FOR UPDATE), as base's AuthzUserFinder.get_by_id does for a user, so two
        changes to its `images` at once wait their turn (docs/plans/12-file-storage.md, Decision 26).
        """
        ...

    @abstractmethod
    async def delete(self, organization: Organization) -> None:
        """Staged like delete_membership(): the row is only gone once the
        caller commits. Deletes the organization row ONLY -- its memberships
        and invitations are removed by the database's ON DELETE CASCADE on
        organization_memberships.organization_id, so this never has to know
        what else belongs to an organization."""
        ...

    @abstractmethod
    def add_membership(self, membership: OrganizationMembership) -> None: ...

    @abstractmethod
    async def get_membership_by_id(
        self,
        organization_id: OrganizationId,
        membership_id: OrganizationMembershipId,
    ) -> OrganizationMembership | None:
        """
        Scoped to ONE organization on purpose: a membership id belonging to
        a different organization resolves to None, exactly as if it didn't
        exist. Every caller already knows which organization it's acting in
        (the organization_id from the URL), so there is no legitimate need
        for an unscoped lookup -- and without the scoping, an ADMIN of one
        organization could act on another organization's member just by
        knowing that membership's id.
        """
        ...

    @abstractmethod
    async def get_membership_for_user(
        self,
        organization_id: OrganizationId,
        user_id: UserId,
    ) -> OrganizationMembership | None:
        """
        This user's row in THIS organization, pending or accepted, or None.
        There's at most one, thanks to the unique (organization_id, user_id)
        constraint. InviteOrganizationMember checks this BEFORE inserting, so
        a duplicate invite becomes MembershipAlreadyExistsError (409), or an
        expired pending row gets refreshed, instead of a raw IntegrityError.
        """
        ...

    @abstractmethod
    async def delete_membership(self, membership: OrganizationMembership) -> None:
        """Staged like add_membership(): the row is only gone once the caller
        commits. Used to decline an invitation, revoke one, remove a member
        or leave an organization."""
        ...

    @abstractmethod
    async def count_owners(self, organization_id: OrganizationId) -> int:
        """Counts this organization's ACCEPTED OWNER memberships whose
        account is ACTIVE -- a pending OWNER invite doesn't count, and nor
        does a deactivated owner, who can't log in to run the organization.
        Used by RemoveOrganizationMember and ChangeOrganizationMemberRole to
        refuse removing or demoting the last real owner."""
        ...
