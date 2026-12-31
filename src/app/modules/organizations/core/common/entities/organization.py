from typing import NewType
from uuid import UUID

from app.base.core.common.entities.base import Entity
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.file_exceptions import FileCountLimitError
from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.core.common.value_objects.visibility import Visibility
from app.modules.organizations.core.common.entities.organization_image import OrganizationImage, OrganizationImageId
from app.modules.organizations.core.common.organization_exceptions import (
    ImageOrderError,
    OrganizationImageNotFoundError,
)
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName

# NewType lives alongside its entity, exactly like ApiKeyId lives alongside
# ApiKey in api_key.py.
OrganizationId = NewType("OrganizationId", UUID)


class Organization(Entity[OrganizationId]):
    """
    A tenant boundary. Deliberately minimal -- no billing/plan/slug fields,
    since this is template scaffolding, not a real product; a fork adds
    whatever SaaS-specific fields it actually needs.

    Who belongs to an organization, and with what role, is NOT modelled
    here -- that lives on OrganizationMembership (a separate join entity),
    so neither Organization nor User ever has to know about the other's
    membership rows.
    """

    def __init__(
        self,
        *,
        id_: OrganizationId,
        name: OrganizationName,
        description: Description,
        created_by_user_id: UserId,
        created_at: UtcDatetime,
        images: list[OrganizationImage] | None = None,
        visibility: Visibility = Visibility.PRIVATE,
    ) -> None:
        super().__init__(id_=id_)
        self.name = name
        # Mandatory: every organization explains itself to the people it
        # invites, so there is no "no description" state to model.
        self.description = description
        # A plain foreign reference to Identity's User, the same kind of
        # reference ApiKey.user_id is -- Organizations depends on Identity,
        # never the other way round.
        # Every new organization has a creator, so the constructor asks for one; once that account
        # is deleted, the reference is cleared (None) and the organization stays
        # (docs/plans/17-security.md, Step 5a; SEC.D5.US.J1.A3).
        self.created_by_user_id: UserId | None = created_by_user_id
        self._created_at = created_at
        # The organization's images, in order; the first is the logo (docs/plans/12-file-storage.md,
        # Decisions 4 and 26). Empty by default, so every existing caller works unchanged. Changed
        # only through add_image, remove_image and reorder_images, which keep the rules.
        self.images: list[OrganizationImage] = list(images) if images is not None else []
        # Who may see the organization's public profile (docs/plans/18-public-profiles.md,
        # Decisions 3 and 4): private by default, so every existing caller keeps a private
        # organization. A plain attribute, like name: ChangeOrganizationVisibility checks who may
        # change it, and any value of Visibility is valid.
        self.visibility = visibility

    @property
    def created_at(self) -> UtcDatetime:
        return self._created_at

    def add_image(self, image: OrganizationImage, *, max_images: int) -> None:
        """
        Adds an image at the end of the list. `max_images` is STORAGE_ORGANIZATION_IMAGES_MAX
        (Decision 5), a setting, so the caller passes it; an organization already holding that many
        is refused (409).
        """
        if len(self.images) >= max_images:
            raise FileCountLimitError
        self.images.append(image)

    def remove_image(self, image_id: OrganizationImageId) -> OrganizationImage:
        """
        Takes the image out of the list and returns it, so the use case can delete its file once the
        change is committed (Decision 17). The images after it move up, so removing the logo makes
        the next image the logo. An id the organization doesn't hold is not found (404).
        """
        for image in self.images:
            if image.id_ == image_id:
                self.images.remove(image)
                return image
        raise OrganizationImageNotFoundError

    def reorder_images(self, image_ids: list[OrganizationImageId]) -> None:
        """
        Puts the images in the order of `image_ids`; the first becomes the logo (Decision 4). The
        list must name every image exactly once, or nothing changes (400).
        """
        by_id = {image.id_: image for image in self.images}
        # Same length and same set of ids means each image appears exactly once: a repeat would
        # leave another out, and an id from elsewhere isn't in the set.
        if len(image_ids) != len(by_id) or set(image_ids) != by_id.keys():
            raise ImageOrderError
        self.images = [by_id[image_id] for image_id in image_ids]
