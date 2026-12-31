import logging
from dataclasses import dataclass
from typing import TypedDict
from uuid import UUID

from app.base.core.common.ports.file_links import FileLinks
from app.base.core.common.public_profile_exceptions import PublicProfileNotFoundError
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.queries.organization_images import shown_image
from app.modules.organizations.core.queries.ports.organization_reader import OrganizationImageQm
from app.modules.organizations.core.queries.ports.public_organization_profile_reader import (
    PublicOrganizationProfileReader,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True, kw_only=True)
class GetPublicOrganizationProfileRequest:
    organization_id: UUID


class PublicOrganizationProfileQm(TypedDict):
    # Exactly what anyone may see (docs/plans/18-public-profiles.md, Decision 7): never the members,
    # the member count, roles, documents, the creator or dates (PUB.D3.AT.J1.A2).
    id: UUID
    name: str
    description: str
    images: list[OrganizationImageQm]  # in position order, the logo first


class GetPublicOrganizationProfile:
    """
    - An organization's public profile (docs/plans/18-public-profiles.md, Step 6; PUB.D1.VI.J1.A1):
      its id, name, description and images, each image with its link.
    - Open to anyone, with or without an account: no CurrentUserService, so it never asks who is
      calling.
    - A private organization and one that doesn't exist are both "Profile not found." (404), so
      nobody can tell them apart (PUB.D3.AT.J1.A1).
    """

    def __init__(
        self,
        public_organization_profile_reader: PublicOrganizationProfileReader,
        file_links: FileLinks,
    ) -> None:
        self._public_organization_profile_reader = public_organization_profile_reader
        # The images' links only (plan 12, Decision 34): read-only.
        self._file_links = file_links

    async def execute(self, request: GetPublicOrganizationProfileRequest) -> PublicOrganizationProfileQm:
        logger.info("Get public organization profile: started.")
        stored = await self._public_organization_profile_reader.get_public_profile(
            OrganizationId(request.organization_id)
        )
        if stored is None:
            logger.info("Get public organization profile: none here.")
            raise PublicProfileNotFoundError
        logger.info("Get public organization profile: done.")
        return PublicOrganizationProfileQm(
            id=stored["id"],
            name=stored["name"],
            description=stored["description"],
            images=[shown_image(image, self._file_links) for image in stored["images"]],
        )
