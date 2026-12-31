"""
A user's `images` field (docs/plans/12-file-storage.md, Step 7; Decision 26 and its exception in
AGENTS.md Clause 10.2): an ordered list of UserImage, at most User.MAX_IMAGES (1), changed only
through the user's own methods. In a file of its own, so the original author's test_user.py stays
as it was.
"""

import hashlib
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.base.core.common.entities.types_ import UserId, UserPasswordHash, UserRole
from app.base.core.common.entities.user import User
from app.base.core.common.entities.user_image import UserImage, UserImageId
from app.base.core.common.file_exceptions import FileCountLimitError, UserImageNotFoundError
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.phone_number import PhoneNumber
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.username import Username
from app.base.core.common.value_objects.utc_datetime import UtcDatetime

_NOW = UtcDatetime(datetime(2026, 12, 25, 10, 0, tzinfo=UTC))


def _user() -> User:
    # Built exactly as every existing caller builds a User, with no images argument.
    return User(
        id_=UserId(uuid4()),
        username=Username("tony-stark"),
        email=Email("tony.stark@starkindustries.com"),
        phone_number=PhoneNumber("27821000012"),
        password_hash=UserPasswordHash(b"not-a-real-hash"),
        role=UserRole.USER,
        is_active=True,
        created_at=_NOW,
        updated_at=_NOW,
    )


def _image(user: User) -> UserImage:
    content = b"a JPEG's bytes"
    return UserImage(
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
        created_at=_NOW,
    )


@pytest.mark.story("FIL.D1.US.J1.A2")
def test_a_user_built_without_images_has_an_empty_list() -> None:
    # The argument's empty default keeps every existing caller working unchanged (UserService, the
    # test factories, the seed script), as description's None default did.
    assert _user().images == []


@pytest.mark.story("FIL.D1.US.J1.A1")
def test_a_user_holds_the_image_added() -> None:
    sut = _user()
    image = _image(sut)

    sut.add_image(image)

    assert sut.images == [image]


@pytest.mark.story("FIL.D1.US.J1.A1")
def test_a_second_image_is_refused_and_the_first_is_kept() -> None:
    # At most one picture per user (Decision 5), checked by the user itself (Decision 26).
    sut = _user()
    first = _image(sut)
    sut.add_image(first)

    with pytest.raises(FileCountLimitError):
        sut.add_image(_image(sut))

    assert sut.MAX_IMAGES == 1
    assert sut.images == [first]


@pytest.mark.story("FIL.D1.US.J1.A3")
def test_removing_an_image_takes_it_out_of_the_list_and_returns_it() -> None:
    # Returned, so the use case can delete its file once the change is committed (Decision 17).
    sut = _user()
    image = _image(sut)
    sut.add_image(image)

    removed = sut.remove_image(image.id_)

    assert removed is image
    assert sut.images == []


@pytest.mark.story("FIL.D1.US.J1.A3")
def test_removing_an_image_the_user_doesnt_have_is_not_found() -> None:
    sut = _user()
    sut.add_image(_image(sut))

    with pytest.raises(UserImageNotFoundError):
        sut.remove_image(UserImageId(uuid4()))

    assert len(sut.images) == 1
