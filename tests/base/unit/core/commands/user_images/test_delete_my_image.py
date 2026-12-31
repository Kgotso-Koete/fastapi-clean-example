import hashlib
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.base.core.commands.delete_my_image import DeleteMyImage, DeleteMyImageRequest
from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.entities.user import User
from app.base.core.common.entities.user_image import UserImage, UserImageId
from app.base.core.common.file_exceptions import UserImageNotFoundError
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager
from tests.base.unit.core.commands.user_documents.factories import FakeFileStorage
from tests.base.unit.core.common.authorization.factories import FakeAccessRevoker, FakeIdentityProvider
from tests.base.unit.core.common.services.factories import create_user

# Deleting my profile picture (docs/plans/12-file-storage.md, Step 7; Decisions 17 and 26): the
# user removes it from its `images` field, the change is committed, then its file is deleted.
pytestmark = pytest.mark.story("FIL.D1.US.J1.A3")


class _UserFinder:
    def __init__(self, user: User) -> None:
        self._user = user
        self.for_update_calls: list[bool] = []

    async def get_by_id(self, user_id: UserId, *, for_update: bool = False) -> User | None:
        self.for_update_calls.append(for_update)
        return self._user


class _LoggingTransactionManager(TransactionManager):
    def __init__(self, log: list[str]) -> None:
        self._log = log

    async def commit(self) -> None:
        self._log.append("commit")


async def _user_with_a_picture(storage: FakeFileStorage) -> tuple[User, UserImage]:
    user = create_user()
    content = b"tony's photo"
    key = StorageKey(f"public/users/{user.id_}/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg")
    await storage.save(key, content, "image/jpeg")
    image = UserImage(
        id_=UserImageId(uuid4()),
        stored_file=StoredFile(
            storage_key=key,
            filename=StoredFileName("tony.jpg"),
            content_type="image/jpeg",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            width=1200,
            height=800,
        ),
        created_at=UtcDatetime(datetime(2026, 12, 25, 11, 0, tzinfo=UTC)),
    )
    user.add_image(image)
    return user, image


def _make_sut(
    user: User,
    storage: FakeFileStorage,
    transaction_manager: TransactionManager | None = None,
    finder: _UserFinder | None = None,
) -> DeleteMyImage:
    return DeleteMyImage(
        current_user_service=CurrentUserService(
            identity_provider=FakeIdentityProvider(user.id_),
            authz_user_finder=finder or _UserFinder(user),
            access_revoker=FakeAccessRevoker(),
        ),
        file_storage=storage,
        transaction_manager=transaction_manager or FakeTransactionManager(),
    )


async def test_my_picture_is_removed_then_committed_then_its_file_deleted() -> None:
    log: list[str] = []
    storage = FakeFileStorage(log)
    user, image = await _user_with_a_picture(storage)
    log.clear()
    finder = _UserFinder(user)
    sut = _make_sut(user, storage, _LoggingTransactionManager(log), finder)

    await sut.execute(DeleteMyImageRequest(image_id=image.id_))

    assert user.images == []
    # The row first, then the file (Decision 17): a crash between them leaves a harmless file.
    assert log == ["commit", "delete"]
    assert storage.deleted == [image.stored_file.storage_key]
    # Locked, like the upload, so a delete and an upload at once can't both change the list.
    assert finder.for_update_calls == [True]


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_an_image_i_dont_have_is_not_found_and_nothing_is_deleted() -> None:
    storage = FakeFileStorage()
    user, _ = await _user_with_a_picture(storage)
    transaction_manager = FakeTransactionManager()
    sut = _make_sut(user, storage, transaction_manager)

    with pytest.raises(UserImageNotFoundError):
        await sut.execute(DeleteMyImageRequest(image_id=uuid4()))

    assert (storage.deleted, transaction_manager.commit_call_count, len(user.images)) == ([], 0, 1)
