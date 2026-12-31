from typing import ClassVar

from app.base.core.common.entities.base import Entity
from app.base.core.common.entities.types_ import UserId, UserPasswordHash, UserRole
from app.base.core.common.entities.user_image import UserImage, UserImageId
from app.base.core.common.file_exceptions import FileCountLimitError, UserImageNotFoundError
from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.phone_number import PhoneNumber
from app.base.core.common.value_objects.username import Username
from app.base.core.common.value_objects.utc_datetime import UtcDatetime


class User(Entity[UserId]):
    # A user's picture (docs/plans/12-file-storage.md, Decisions 5 and 26): at most one, still a
    # list so it can grow without a redesign.
    MAX_IMAGES: ClassVar[int] = 1

    def __init__(
        self,
        *,
        id_: UserId,
        username: Username,
        email: Email,
        phone_number: PhoneNumber,
        password_hash: UserPasswordHash,
        role: UserRole,
        is_active: bool,
        created_at: UtcDatetime,
        updated_at: UtcDatetime,
        description: Description | None = None,
        images: list[UserImage] | None = None,
    ) -> None:
        super().__init__(id_=id_)
        self.username = username
        self.email = email
        self.phone_number = phone_number
        self.password_hash = password_hash
        self.role = role
        self.is_active = is_active
        self._created_at = created_at
        self.updated_at = updated_at
        # Optional, so None by default (docs/plans/10-profile-editing.md,
        # decision 1); None means "no description". A plain attribute, like
        # Organization.description: the users mapping handles NULL with a
        # nullable composite (mappings/composite/description.py), so the
        # entity needs no getter or setter.
        self.description = description
        # The user's images, in order (docs/plans/12-file-storage.md, Decision 26; the exception in
        # AGENTS.md Clause 10.2). Empty by default, so every existing caller works unchanged.
        # Changed only through add_image and remove_image, which keep the limit.
        self.images: list[UserImage] = list(images) if images is not None else []

    @property
    def created_at(self) -> UtcDatetime:
        return self._created_at

    def add_image(self, image: UserImage) -> None:
        """Adds an image at the end of the list; a user already holding MAX_IMAGES is refused (409)."""
        if len(self.images) >= self.MAX_IMAGES:
            raise FileCountLimitError
        self.images.append(image)

    def remove_image(self, image_id: UserImageId) -> UserImage:
        """
        Takes the image out of the list and returns it, so the use case can delete its file once
        the change is committed (Decision 17). An id the user doesn't hold is not found (404).
        """
        for image in self.images:
            if image.id_ == image_id:
                self.images.remove(image)
                return image
        raise UserImageNotFoundError
