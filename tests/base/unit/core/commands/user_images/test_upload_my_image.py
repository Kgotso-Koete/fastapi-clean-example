import hashlib
from datetime import UTC, datetime

import pytest

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.commands.upload_my_image import UploadMyImage, UploadMyImageRequest
from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.entities.user import User
from app.base.core.common.file_exceptions import FileCountLimitError, FileTooLargeError
from app.base.core.common.ports.file_inspector import FileRefusedError
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager, FakeUtcTimer
from tests.base.unit.core.commands.user_documents.factories import JPEG, FakeFileInspector, FakeFileStorage
from tests.base.unit.core.common.authorization.factories import FakeAccessRevoker, FakeIdentityProvider
from tests.base.unit.core.common.services.factories import create_user

# Uploading my profile picture (docs/plans/12-file-storage.md, Step 7; Decisions 8, 13, 26 and 27):
# checked as an image by its content, kept byte for byte under a random public key in my folder,
# and added to my `images` field by the user itself, which keeps the limit of one.
pytestmark = pytest.mark.story("FIL.D1.US.J1.A1")

_NOW = UtcDatetime(datetime(2026, 12, 25, 11, 0, tzinfo=UTC))
_JPEG_BYTES = b"a stand-in for tony's photo, location tag and all"
_MAX_BYTES = 1024


class _RecordingAuthzUserFinder:
    """Returns the given user, and records whether it was asked to lock the row."""

    def __init__(self, user: User) -> None:
        self._user = user
        self.for_update_calls: list[bool] = []

    async def get_by_id(self, user_id: UserId, *, for_update: bool = False) -> User | None:
        self.for_update_calls.append(for_update)
        return self._user


class _LoggingTransactionManager(TransactionManager):
    """Writes "commit" into the same log the storage writes into, and can fail as a dead database."""

    def __init__(self, log: list[str], *, fail: bool = False) -> None:
        self._log = log
        self._fail = fail

    async def commit(self) -> None:
        self._log.append("commit")
        if self._fail:
            raise RuntimeError("the database went away")


def _make_sut(
    user: User,
    *,
    file_storage: FakeFileStorage | None = None,
    file_inspector: FakeFileInspector | None = None,
    transaction_manager: TransactionManager | None = None,
    user_finder: _RecordingAuthzUserFinder | None = None,
) -> UploadMyImage:
    return UploadMyImage(
        current_user_service=CurrentUserService(
            identity_provider=FakeIdentityProvider(user.id_),
            authz_user_finder=user_finder or _RecordingAuthzUserFinder(user),
            access_revoker=FakeAccessRevoker(),
        ),
        file_storage=file_storage or FakeFileStorage(),
        file_inspector=file_inspector or FakeFileInspector(JPEG),
        transaction_manager=transaction_manager or FakeTransactionManager(),
        utc_timer=FakeUtcTimer(_NOW),
        max_image_bytes=_MAX_BYTES,
    )


async def test_the_picture_is_kept_byte_for_byte_under_a_public_key_in_my_folder() -> None:
    user = create_user()
    storage = FakeFileStorage()
    sut = _make_sut(user, file_storage=storage)

    await sut.execute(UploadMyImageRequest(filename="Tony at the lab.jpg", content=_JPEG_BYTES))

    [image] = user.images
    stored = image.stored_file
    # Public, since anyone with its link may see it (Decisions 11, 15 and 27).
    assert stored.storage_key.value.startswith(f"public/users/{user.id_}/images/")
    assert stored.storage_key.value.endswith(".jpg")
    # Byte for byte: no resizing, re-saving or metadata removal (Decision 8).
    assert storage.files == {stored.storage_key: _JPEG_BYTES}
    assert stored.sha256 == hashlib.sha256(_JPEG_BYTES).hexdigest()
    assert stored.filename == StoredFileName("Tony-at-the-lab.jpg")
    assert (stored.content_type, stored.size_bytes) == ("image/jpeg", len(_JPEG_BYTES))
    assert (stored.width, stored.height) == (1200, 800)
    assert image.created_at == _NOW


async def test_the_answer_carries_the_images_fields_and_its_link() -> None:
    user = create_user()
    sut = _make_sut(user)

    response = await sut.execute(UploadMyImageRequest(filename="tony.jpg", content=_JPEG_BYTES))

    [image] = user.images
    assert response == {
        "id": image.id_,
        # From the storage port (Decision 9); on disk, the app's own files route (Decision 15).
        "url": f"/files/{image.stored_file.storage_key.value}",
        "filename": "tony.jpg",
        "content_type": "image/jpeg",
        "size_bytes": len(_JPEG_BYTES),
        "sha256": hashlib.sha256(_JPEG_BYTES).hexdigest(),
        "width": 1200,
        "height": 800,
        "position": 0,
        "created_at": _NOW.value,
    }


async def test_the_file_is_written_before_the_change_is_committed() -> None:
    log: list[str] = []
    sut = _make_sut(
        create_user(), file_storage=FakeFileStorage(log), transaction_manager=_LoggingTransactionManager(log)
    )

    await sut.execute(UploadMyImageRequest(filename="tony.jpg", content=_JPEG_BYTES))

    assert log == ["save", "commit"]


async def test_a_failed_commit_deletes_the_file_it_wrote() -> None:
    log: list[str] = []
    storage = FakeFileStorage(log)
    sut = _make_sut(create_user(), file_storage=storage, transaction_manager=_LoggingTransactionManager(log, fail=True))

    with pytest.raises(RuntimeError, match="the database went away"):
        await sut.execute(UploadMyImageRequest(filename="tony.jpg", content=_JPEG_BYTES))

    assert log == ["save", "commit", "delete"]
    assert storage.files == {}


async def test_the_users_row_is_locked_so_two_uploads_cant_both_take_the_one_place() -> None:
    user = create_user()
    finder = _RecordingAuthzUserFinder(user)
    sut = _make_sut(user, user_finder=finder)

    await sut.execute(UploadMyImageRequest(filename="tony.jpg", content=_JPEG_BYTES))

    assert finder.for_update_calls == [True]


async def test_a_second_picture_is_refused_and_stores_nothing() -> None:
    # The user refuses it (Decision 26) before any file is written.
    user = create_user()
    storage = FakeFileStorage()
    sut = _make_sut(user, file_storage=storage)
    await sut.execute(UploadMyImageRequest(filename="first.jpg", content=_JPEG_BYTES))
    files_before = dict(storage.files)

    with pytest.raises(FileCountLimitError):
        await sut.execute(UploadMyImageRequest(filename="second.jpg", content=_JPEG_BYTES))

    assert storage.files == files_before
    assert len(user.images) == 1


@pytest.mark.story("FIL.D5.AT.J1.A1")
async def test_a_file_that_isnt_an_allowed_image_stores_nothing() -> None:
    user = create_user()
    storage = FakeFileStorage()
    transaction_manager = FakeTransactionManager()
    sut = _make_sut(
        user,
        file_storage=storage,
        file_inspector=FakeFileInspector(refuse=True),
        transaction_manager=transaction_manager,
    )

    with pytest.raises(FileRefusedError):
        await sut.execute(UploadMyImageRequest(filename="photo.jpg", content=b"<svg onload=alert(1)>"))

    assert (storage.files, user.images, transaction_manager.commit_call_count) == ({}, [], 0)


@pytest.mark.story("FIL.D5.AT.J1.A3")
async def test_a_picture_over_the_size_limit_is_refused_before_it_is_inspected() -> None:
    storage = FakeFileStorage()
    inspector = FakeFileInspector(JPEG)
    sut = _make_sut(create_user(), file_storage=storage, file_inspector=inspector)

    with pytest.raises(FileTooLargeError):
        await sut.execute(UploadMyImageRequest(filename="huge.jpg", content=b"x" * (_MAX_BYTES + 1)))

    assert (storage.files, inspector.inspected) == ({}, [])
