import hashlib
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.user import User
from app.base.core.common.entities.user_image import UserImage, UserImageId
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.username import Username
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.core.common.value_objects.visibility import Visibility
from app.base.outbound.adapters.sqla_public_user_profile_reader import SqlaPublicUserProfileReader
from app.base.outbound.adapters.sqla_user_profile_visibility_repository import SqlaUserProfileVisibilityRepository
from tests.base.integration.with_infra.factories import create_user

# Finding a person for a visitor (docs/plans/18-public-profiles.md, Step 11; Decision 12): only an
# active account whose owner made its profile public. Built against it_session directly, with no DI
# container. Private, deactivated and missing all give None, which the query use case turns into
# one 404 (PUB.D3.AT.J1.A1).


async def _persist_user(
    it_session: AsyncSession,
    it_user_service: UserService,
    *,
    username: str,
    visibility: Visibility | None,
    is_active: bool = True,
    with_picture: bool = False,
) -> User:
    # visibility=None writes no choice at all, as for every account until its owner makes one.
    user = create_user(it_user_service, raw_username=username, is_active=is_active)
    if with_picture:
        content = b"tony's photo"
        user.add_image(
            UserImage(
                id_=UserImageId(uuid4()),
                stored_file=StoredFile(
                    storage_key=StorageKey.new(StorageVisibility.PUBLIC, f"users/{user.id_}/images", ".jpg"),
                    filename=StoredFileName("tony-at-the-lab.jpg"),
                    content_type="image/jpeg",
                    size_bytes=len(content),
                    sha256=hashlib.sha256(content).hexdigest(),
                    width=1200,
                    height=800,
                ),
                created_at=UtcDatetime(datetime(2026, 12, 31, 9, 0, tzinfo=UTC)),
            )
        )
    it_session.add(user)
    await it_session.commit()
    if visibility is not None:
        await SqlaUserProfileVisibilityRepository(it_session).set_visibility(user.id_, visibility)
        await it_session.commit()
    it_session.expunge_all()
    return user


@pytest.mark.story("PUB.D2.VI.J1.A1")
async def test_a_public_active_account_is_found_with_its_picture(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    tony = await _persist_user(
        it_session, it_user_service, username="tony-stark", visibility=Visibility.PUBLIC, with_picture=True
    )

    found = await SqlaPublicUserProfileReader(it_session).get_public_profile(Username("tony-stark"))

    assert found is not None
    assert found.id_ == tony.id_
    # Loaded with the account, as every user load does (plan 12, Decision 26).
    assert [image.stored_file.filename.value for image in found.images] == ["tony-at-the-lab.jpg"]


@pytest.mark.story("PUB.D3.AT.J1.A1")
@pytest.mark.parametrize(
    ("visibility", "is_active"),
    [
        pytest.param(None, True, id="never_chose"),
        pytest.param(Visibility.PRIVATE, True, id="made_private"),
        pytest.param(Visibility.PUBLIC, False, id="public_but_deactivated"),
    ],
)
async def test_a_private_or_deactivated_account_is_not_found(
    it_session: AsyncSession,
    it_user_service: UserService,
    visibility: Visibility | None,
    is_active: bool,
) -> None:
    await _persist_user(
        it_session, it_user_service, username="peter-parker", visibility=visibility, is_active=is_active
    )

    assert await SqlaPublicUserProfileReader(it_session).get_public_profile(Username("peter-parker")) is None


@pytest.mark.story("PUB.D3.AT.J1.A1")
async def test_a_username_nobody_has_is_not_found(it_session: AsyncSession) -> None:
    assert await SqlaPublicUserProfileReader(it_session).get_public_profile(Username("nobody-at-all")) is None
