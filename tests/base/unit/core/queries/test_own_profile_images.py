"""
My own profile with its `images` field (docs/plans/12-file-storage.md, Step 7; Decisions 26, 33
and 34): GetOwnProfile answers OwnProfileQm, UserQm's fields plus my images, each with its link
from the read-only FileLinks port. In a file of its own, so test_get_own_profile.py stays as it was.
"""

import hashlib
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.base.core.common.entities.user import User
from app.base.core.common.entities.user_image import UserImage, UserImageId
from app.base.core.common.ports.file_links import FileLinks
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.core.queries.get_own_profile import GetOwnProfile
from app.base.core.queries.models.own_profile import OwnProfileQm, UserImageQm
from tests.base.unit.core.common.authorization.factories import create_current_user_service
from tests.base.unit.core.common.services.factories import create_user

_UPLOADED_AT = datetime(2026, 12, 25, 11, 0, tzinfo=UTC)


class FakeFileLinks(FileLinks):
    """Answers as the disk adapter does (Decision 15): the app's own files route, then the key."""

    def public_url(self, key: StorageKey) -> str:
        return f"/files/{key.value}"


def add_picture(user: User) -> UserImage:
    """Gives the user one stored picture, as UploadMyImage would have."""
    content = b"tony's photo"
    image = UserImage(
        id_=UserImageId(uuid4()),
        stored_file=StoredFile(
            storage_key=StorageKey(f"public/users/{user.id_}/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg"),
            filename=StoredFileName("tony-at-the-lab.jpg"),
            content_type="image/jpeg",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            width=1200,
            height=800,
        ),
        created_at=UtcDatetime(_UPLOADED_AT),
    )
    user.add_image(image)
    return image


def expected_image(image: UserImage) -> UserImageQm:
    stored = image.stored_file
    return UserImageQm(
        id=image.id_,
        url=f"/files/{stored.storage_key.value}",
        filename=stored.filename.value,
        content_type=stored.content_type,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        width=stored.width,
        height=stored.height,
        position=0,
        created_at=_UPLOADED_AT,
    )


@pytest.mark.story("FIL.D1.US.J1.A2")
async def test_my_profile_shows_my_picture_with_its_link() -> None:
    user = create_user()
    image = add_picture(user)
    sut = GetOwnProfile(current_user_service=create_current_user_service(user), file_links=FakeFileLinks())

    result = await sut.execute()

    assert result == OwnProfileQm(
        id=user.id_,
        username=user.username.value,
        email=user.email.value,
        phone_number=user.phone_number.value,
        role=user.role.value,
        is_active=user.is_active,
        created_at=user.created_at.value,
        updated_at=user.updated_at.value,
        description=None,
        images=[expected_image(image)],
    )


@pytest.mark.story("FIL.D1.US.J1.A2")
async def test_my_profile_without_a_picture_shows_an_empty_list() -> None:
    user = create_user()
    sut = GetOwnProfile(current_user_service=create_current_user_service(user), file_links=FakeFileLinks())

    result = await sut.execute()

    assert result.images == []
