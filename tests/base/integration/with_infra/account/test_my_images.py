"""
My profile picture through the real app (docs/plans/12-file-storage.md, Step 7; Decision 26):

    POST   /api/v1/account/images/              UploadMyImage
    DELETE /api/v1/account/images/{image_id}/   DeleteMyImage

and the picture in my own profile's `images` field (GET /api/v1/account/profile/). The images are
made by Pillow inside each test and checked by the real PillowFileInspector; files go to the test's
own temporary folder (it_storage_settings).
"""

import hashlib
import io
from pathlib import Path
from typing import Any, Final
from uuid import uuid4

import httpx2
import pytest
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from tests.base.integration.with_infra.account.constants import LOG_OUT_ENDPOINT, PROFILE_ENDPOINT
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.csrf import CSRF_HEADER
from tests.base.integration.with_infra.factories import create_raw_password, create_user_with_password

IMAGES_ENDPOINT: Final[str] = "/api/v1/account/images/"


def _jpeg(color: str = "red") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (120, 80), color).save(buffer, format="JPEG")
    return buffer.getvalue()


def _stored_files(root: Path) -> list[Path]:
    # Every file under the storage folder. A plain function: async tests may not touch the disk.
    return [path for path in root.rglob("*") if path.is_file()]


async def _log_in_new_user(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    await authenticate(it_client, user.username.value, password)


async def _upload(it_client: httpx2.AsyncClient, filename: str, content: bytes) -> httpx2.Response:
    # One multipart field, "file". The claimed type is ignored: the app checks the bytes.
    return await it_client.post(IMAGES_ENDPOINT, files={"file": (filename, content, "text/plain")})


@pytest.mark.story("FIL.D1.US.J1.A1")
async def test_uploading_a_jpeg_answers_201_with_its_fields(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)
    jpeg = _jpeg()

    r = await _upload(it_client, "Tony at the lab.jpg", jpeg)

    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    assert body["filename"] == "Tony-at-the-lab.jpg"
    assert body["content_type"] == "image/jpeg"
    assert body["size_bytes"] == len(jpeg)
    assert body["sha256"] == hashlib.sha256(jpeg).hexdigest()
    assert (body["width"], body["height"]) == (120, 80)
    assert body["position"] == 0
    # Its link (Decision 15): the app's own files route, then a public key in my folder.
    assert body["url"].startswith("/files/public/users/")
    assert "storage_key" not in body


@pytest.mark.story("FIL.D1.US.J1.A2")
async def test_my_profile_shows_the_picture_i_uploaded(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)
    uploaded = (await _upload(it_client, "tony.jpg", _jpeg())).json()

    profile = (await it_client.get(PROFILE_ENDPOINT)).json()

    assert profile["images"] == [uploaded]


@pytest.mark.story("FIL.D1.US.J1.A1")
async def test_a_second_picture_is_409_and_nothing_more_is_stored(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)
    assert (await _upload(it_client, "first.jpg", _jpeg("red"))).status_code == 201

    r = await _upload(it_client, "second.jpg", _jpeg("blue"))

    assert r.status_code == 409, r.text
    assert len(_stored_files(tmp_path)) == 1
    assert len((await it_client.get(PROFILE_ENDPOINT)).json()["images"]) == 1


@pytest.mark.story("FIL.D5.AT.J1.A1")
async def test_a_file_that_isnt_an_allowed_image_is_400_and_nothing_is_stored(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    # An SVG named like a JPEG: it could carry a script, so SVG is never accepted (Decision 13).
    await _log_in_new_user(it_client, it_session, it_user_service)

    r = await _upload(it_client, "avatar.jpg", b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>')

    assert r.status_code == 400, r.text
    assert _stored_files(tmp_path) == []


@pytest.mark.story("FIL.D1.US.J1.A3")
async def test_a_deleted_picture_is_gone_from_my_profile_and_from_storage(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)
    uploaded = (await _upload(it_client, "tony.jpg", _jpeg())).json()

    r = await it_client.delete(f"{IMAGES_ENDPOINT}{uploaded['id']}/")

    assert r.status_code == 204
    assert (await it_client.get(PROFILE_ENDPOINT)).json()["images"] == []
    assert _stored_files(tmp_path) == []


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_someone_elses_picture_is_404_to_delete(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)
    owners = (await _upload(it_client, "tony.jpg", _jpeg())).json()
    assert (await it_client.delete(LOG_OUT_ENDPOINT)).status_code == 204
    await _log_in_new_user(it_client, it_session, it_user_service)

    unknown = await it_client.delete(f"{IMAGES_ENDPOINT}{uuid4()}/")
    someone_elses = await it_client.delete(f"{IMAGES_ENDPOINT}{owners['id']}/")

    # The owner's picture looks exactly like one that never existed, and stays stored.
    assert (unknown.status_code, someone_elses.status_code) == (404, 404)
    assert len(_stored_files(tmp_path)) == 1


@pytest.mark.story("FIL.D1.US.J1.A1")
async def test_without_logging_in_uploading_is_401(it_client: httpx2.AsyncClient) -> None:
    assert (await _upload(it_client, "tony.jpg", _jpeg())).status_code == 401


@pytest.mark.story("FIL.D5.AT.J2.A2")
async def test_an_upload_without_the_csrf_token_is_403(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)
    del it_client.headers[CSRF_HEADER]

    r = await _upload(it_client, "tony.jpg", _jpeg())

    assert r.status_code == 403, r.text
    assert _stored_files(tmp_path) == []


@pytest.mark.story("FIL.D1.US.J1.A1")
@pytest.mark.story("FIL.D1.US.J1.A2")
@pytest.mark.story("FIL.D1.US.J1.A3")
async def test_journey_upload_see_on_my_profile_delete(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # The whole journey through the real stack (AGENTS.md Clause 8.5(c)).
    await _log_in_new_user(it_client, it_session, it_user_service)

    uploaded = (await _upload(it_client, "tony.jpg", _jpeg())).json()
    shown = (await it_client.get(PROFILE_ENDPOINT)).json()["images"]
    deleted = await it_client.delete(f"{IMAGES_ENDPOINT}{uploaded['id']}/")

    assert shown == [uploaded]
    assert deleted.status_code == 204
    assert (await it_client.get(PROFILE_ENDPOINT)).json()["images"] == []
