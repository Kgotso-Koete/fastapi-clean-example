"""
The user's own profile, with their `images` field (docs/plans/12-file-storage.md, Step 7;
Decisions 26, 33 and 34): what GetOwnProfile and UpdateOwnProfile answer. UserQm stays as the
original author wrote it, for LogIn, SignUp and the admin users list, which describes other users
and shows no pictures.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.base.core.common.entities.user import User
from app.base.core.common.ports.file_links import FileLinks


@dataclass(frozen=True, slots=True)
class UserImageQm:
    # An image's fields (the plan's "What the API returns"): never its storage key, but its link
    # (Decision 9).
    id: UUID
    url: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    position: int
    created_at: datetime


@dataclass(frozen=True, slots=True)
class OwnProfileQm:
    # UserQm's fields, in its order, then the images.
    id: UUID
    username: str
    email: str
    phone_number: str
    role: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
    description: str | None
    # In position order; [] when the user has no picture.
    images: list[UserImageQm]


def own_profile_from(user: User, file_links: FileLinks) -> OwnProfileQm:
    """The user's own profile, each image with its link from the read-only FileLinks port."""
    return OwnProfileQm(
        id=user.id_,
        username=user.username.value,
        email=user.email.value,
        phone_number=user.phone_number.value,
        role=user.role.value,
        is_active=user.is_active,
        created_at=user.created_at.value,
        updated_at=user.updated_at.value,
        description=user.description.value if user.description is not None else None,
        images=user_images_shown(user, file_links),
    )


def user_images_shown(user: User, file_links: FileLinks) -> list[UserImageQm]:
    """
    The user's images as an answer shows them, in order, each with its link and never its storage
    key. Its own function since docs/plans/18-public-profiles.md, Step 12: the public profile shows
    them the same way.
    """
    return [
        UserImageQm(
            id=image.id_,
            url=file_links.public_url(image.stored_file.storage_key),
            filename=image.stored_file.filename.value,
            content_type=image.stored_file.content_type,
            size_bytes=image.stored_file.size_bytes,
            sha256=image.stored_file.sha256,
            width=image.stored_file.width,
            height=image.stored_file.height,
            position=position,
            created_at=image.created_at.value,
        )
        for position, image in enumerate(user.images)
    ]
