from abc import abstractmethod
from typing import Protocol, TypedDict
from uuid import UUID

from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.queries.ports.organization_reader import StoredOrganizationImageQm


class StoredPublicOrganizationQm(TypedDict):
    """
    A public organization as stored (docs/plans/18-public-profiles.md, Step 5): only the fields its
    public profile shows (Decision 7), with its images' storage keys, which the query use case turns
    into links and never sends (plan 12, Decision 9).
    """

    id: UUID
    name: str
    description: str
    images: list[StoredOrganizationImageQm]  # in position order, the logo first


class PublicOrganizationProfileReader(Protocol):
    """
    Reads an organization for someone who may have no account (Decision 12). Its own port, of one
    method, so the existing OrganizationReader and its fake don't change; SqlaOrganizationReader
    implements both, as it implements MembershipExportReader.
    """

    @abstractmethod
    async def get_public_profile(self, organization_id: OrganizationId) -> StoredPublicOrganizationQm | None:
        """The organization when it is public; None when it is private or no organization has this
        id, the two kept alike so nobody can tell them apart (PUB.D3.AT.J1.A1)."""
        ...
