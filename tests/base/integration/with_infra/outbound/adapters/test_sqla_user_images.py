import hashlib
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.entities.user_image import UserImage, UserImageId
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.outbound.adapters.sqla_user_tx_storage import SqlaUserTxStorage
from app.base.outbound.persistence_sqla.mappings.user import users_table
from app.base.outbound.persistence_sqla.mappings.user_image import user_images_table
from tests.base.integration.with_infra.factories import create_user

# A user's `images` field in the real Postgres tables (docs/plans/12-file-storage.md, Step 7;
# Decision 26): stored as the rows of user_images and loaded with the user, through the original
# author's SqlaUserTxStorage, unchanged. Each test reads the user back from the database, not from
# the session's memory.

_UPLOADED_AT = datetime(2026, 12, 25, 11, 0, tzinfo=UTC)


async def _persist_user(it_session: AsyncSession, it_user_service: UserService) -> UserId:
    user = create_user(it_user_service)
    it_session.add(user)
    await it_session.commit()
    return user.id_


def _image(user_id: UserId) -> UserImage:
    content = b"tony's photo"
    return UserImage(
        id_=UserImageId(uuid4()),
        stored_file=StoredFile(
            storage_key=StorageKey(f"public/users/{user_id}/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg"),
            filename=StoredFileName("tony-at-the-lab.jpg"),
            content_type="image/jpeg",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            width=1200,
            height=800,
        ),
        created_at=UtcDatetime(_UPLOADED_AT),
    )


async def _rows(it_session: AsyncSession, user_id: UserId) -> int:
    stmt = select(func.count()).select_from(user_images_table).where(user_images_table.c.user_id == user_id)
    return (await it_session.execute(stmt)).scalar_one()


@pytest.mark.story("FIL.D1.US.J1.A1")
async def test_an_image_added_to_a_user_comes_back_with_the_user(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user_id = await _persist_user(it_session, it_user_service)
    storage = SqlaUserTxStorage(it_session)
    user = await storage.get_by_id(user_id)
    assert user is not None
    image = _image(user_id)
    user.add_image(image)
    await it_session.commit()
    it_session.expunge_all()

    reloaded = await SqlaUserTxStorage(it_session).get_by_id(user_id)

    assert reloaded is not None
    [loaded] = reloaded.images
    assert loaded.id_ == image.id_
    assert loaded.stored_file == image.stored_file
    assert loaded.created_at == image.created_at
    # Its place in the list is its position, 0 for a user's one picture.
    position = (
        await it_session.execute(select(user_images_table.c.position).where(user_images_table.c.id == image.id_))
    ).scalar_one()
    assert position == 0


@pytest.mark.story("FIL.D1.US.J1.A2")
async def test_a_user_without_images_comes_back_with_an_empty_list(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user_id = await _persist_user(it_session, it_user_service)
    it_session.expunge_all()

    reloaded = await SqlaUserTxStorage(it_session).get_by_id(user_id)

    assert reloaded is not None
    assert reloaded.images == []


@pytest.mark.story("FIL.D1.US.J1.A3")
async def test_a_removed_image_leaves_no_row(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user_id = await _persist_user(it_session, it_user_service)
    user = await SqlaUserTxStorage(it_session).get_by_id(user_id)
    assert user is not None
    image = _image(user_id)
    user.add_image(image)
    await it_session.commit()

    user.remove_image(image.id_)
    await it_session.commit()
    it_session.expunge_all()

    reloaded = await SqlaUserTxStorage(it_session).get_by_id(user_id)
    assert reloaded is not None
    assert reloaded.images == []
    assert await _rows(it_session, user_id) == 0


@pytest.mark.story("FIL.D6.SY.J1.A1")
async def test_a_deleted_accounts_images_go_with_it(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # The rows leave with their owner by ON DELETE CASCADE (Decision 18); the files themselves are
    # deleted by Step 10's handler.
    user_id = await _persist_user(it_session, it_user_service)
    user = await SqlaUserTxStorage(it_session).get_by_id(user_id)
    assert user is not None
    user.add_image(_image(user_id))
    await it_session.commit()
    it_session.expunge_all()

    await it_session.execute(delete(users_table).where(users_table.c.id == user_id))
    await it_session.commit()

    assert await _rows(it_session, user_id) == 0
