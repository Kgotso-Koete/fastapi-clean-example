"""
The app's own files route, through the real app (docs/plans/12-file-storage.md, Decisions 15 and 35):

    GET /files/{key}    a public picture, to anyone, logged in or not (disk only)

On disk the app serves `public/` itself, since no bucket address exists to send people to. A
picture's `url` in my profile is this route plus its key. Files go to the test's own temporary
folder (it_storage_settings), whose root is tmp_path.
"""

import hashlib
import io
from pathlib import Path
from typing import Final
from uuid import uuid4

import httpx2
import pytest
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from tests.base.integration.with_infra.account.constants import LOG_OUT_ENDPOINT
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.factories import create_raw_password, create_user_with_password

IMAGES_ENDPOINT: Final[str] = "/api/v1/account/images/"
DOCUMENTS_ENDPOINT: Final[str] = "/api/v1/account/documents/"


def _jpeg() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (120, 80), "red").save(buffer, format="JPEG")
    return buffer.getvalue()


def _stored_keys(root: Path) -> list[str]:
    # Every stored file's key: its path under the storage folder (Decision 27). A plain function,
    # since async tests may not touch the disk.
    return [path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()]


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


@pytest.mark.story("FIL.D1.US.J1.A2")
async def test_my_pictures_url_serves_it_byte_for_byte_to_anyone(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)
    jpeg = _jpeg()
    uploaded = (await it_client.post(IMAGES_ENDPOINT, files={"file": ("tony.jpg", jpeg, "image/jpeg")})).json()
    # Logged out, so only a route open to anyone can answer (Decision 15).
    assert (await it_client.delete(LOG_OUT_ENDPOINT)).status_code == 204

    r = await it_client.get(uploaded["url"])

    assert r.status_code == 200, r.text
    # The bytes stored, unchanged (Decision 8), with the fingerprint the upload reported.
    assert r.content == jpeg
    assert hashlib.sha256(r.content).hexdigest() == uploaded["sha256"]
    assert r.headers["content-type"] == "image/jpeg"
    # The browser trusts that type and never guesses another from the bytes (Decision 15).
    assert r.headers["x-content-type-options"] == "nosniff"
    # A key is never reused, so a copy may be kept for a year without asking again (Decision 15).
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_a_private_document_is_404_on_the_files_route_though_it_is_stored(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    # A real upload puts a real private file on disk, so only the route's refusal of `private/`
    # can stop it here, and not the file being missing.
    await _log_in_new_user(it_client, it_session, it_user_service)
    pdf = b"%PDF-1.7\n a tiny stand-in for a signed contract"
    assert (
        await it_client.post(DOCUMENTS_ENDPOINT, files={"file": ("contract.pdf", pdf, "application/pdf")})
    ).status_code == 201
    [private_key] = _stored_keys(tmp_path)
    assert private_key.startswith("private/users/")

    r = await it_client.get(f"/files/{private_key}")

    assert r.status_code == 404, r.text
    assert pdf not in r.content


@pytest.mark.story("FIL.D1.US.J1.A2")
async def test_a_picture_that_isnt_stored_is_404(it_client: httpx2.AsyncClient) -> None:
    r = await it_client.get(f"/files/public/users/{uuid4()}/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg")

    assert r.status_code == 404, r.text


@pytest.mark.story("FIL.D5.AT.J1.A2")
async def test_a_key_no_stored_file_could_have_is_404(it_client: httpx2.AsyncClient) -> None:
    # A space is never in a key (Decision 12): the key is refused before the disk is touched, and
    # answered like any other file that isn't there, not with an error that describes the rules.
    r = await it_client.get("/files/public/users/not%20a%20folder/images/x.jpg")

    assert r.status_code == 404, r.text
