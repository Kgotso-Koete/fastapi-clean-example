"""
A user's private documents through the real app (docs/plans/12-file-storage.md, Step 6):

    GET    /api/v1/account/documents/                          ListMyDocuments
    POST   /api/v1/account/documents/                          UploadMyDocument
    GET    /api/v1/account/documents/{document_id}/download/   DownloadMyDocument
    DELETE /api/v1/account/documents/{document_id}/            DeleteMyDocument

Files go to each test's own temporary folder (it_storage_settings), with small limits so the
bodies stay small: 1 KiB per document, 2 documents per user.
"""

import hashlib
from pathlib import Path
from typing import Any, Final

import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.user import User
from app.base.core.common.services.user import UserService
from app.shared.main.config.settings import StorageSettings
from tests.base.integration.with_infra.account.constants import LOG_OUT_ENDPOINT
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.csrf import CSRF_HEADER
from tests.base.integration.with_infra.factories import create_raw_password, create_user_with_password

DOCUMENTS_ENDPOINT: Final[str] = "/api/v1/account/documents/"

_MAX_BYTES: Final[int] = 1024
_MAX_DOCUMENTS: Final[int] = 2

_CONTRACT: Final[bytes] = b"%PDF-1.7\n natasha's signed employment contract"
_INVOICE: Final[bytes] = b"%PDF-1.7\n an invoice"


@pytest.fixture
def it_storage_settings(tmp_path: Path) -> StorageSettings:
    # Overrides the shared fixture in conftest.py: the same temporary folder, smaller limits.
    return StorageSettings(LOCAL_ROOT=tmp_path, DOCUMENT_MAX_BYTES=_MAX_BYTES, DOCUMENTS_MAX=_MAX_DOCUMENTS)


async def _log_in_new_user(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> User:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    await authenticate(it_client, user.username.value, password)
    return user


async def _upload(it_client: httpx2.AsyncClient, filename: str, content: bytes) -> httpx2.Response:
    # One multipart field, "file", as a browser's file input sends it. The type the browser claims
    # (text/plain here) is ignored: the app decides the type from the bytes (Decision 14).
    return await it_client.post(DOCUMENTS_ENDPOINT, files={"file": (filename, content, "text/plain")})


def _download_url(document_id: str) -> str:
    return f"{DOCUMENTS_ENDPOINT}{document_id}/download/"


def _stored_files(root: Path) -> list[Path]:
    # Every file under the storage folder. A plain function: async tests may not touch the disk.
    return [path for path in root.rglob("*") if path.is_file()]


@pytest.mark.story("FIL.D3.US.J2.A1")
async def test_uploading_a_pdf_answers_201_with_its_fields(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)

    r = await _upload(it_client, "Employment Contract.pdf", _CONTRACT)

    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    assert body["filename"] == "Employment-Contract.pdf"
    assert body["content_type"] == "application/pdf"
    assert body["size_bytes"] == len(_CONTRACT)
    assert body["sha256"] == hashlib.sha256(_CONTRACT).hexdigest()
    assert body["width"] is None
    assert body["height"] is None
    assert body["download_url"] == _download_url(body["id"])
    # Never where the file is (Decision 9).
    assert "storage_key" not in body


@pytest.mark.story("FIL.D5.AT.J1.A1")
async def test_a_file_that_isnt_a_pdf_or_an_image_is_400_and_nothing_is_stored(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)

    # An HTML page named like a PDF: its name and claimed type say PDF, its bytes don't.
    r = await _upload(it_client, "invoice.pdf", b"<html><script>alert(1)</script></html>")

    assert r.status_code == 400, r.text
    assert _stored_files(tmp_path) == []
    listed = await it_client.get(DOCUMENTS_ENDPOINT)
    assert listed.json() == {"documents": []}


@pytest.mark.story("FIL.D5.AT.J1.A3")
async def test_a_file_over_the_document_limit_is_413_and_nothing_is_stored(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)

    # One byte over the 1 KiB limit: within the route's body limit, refused by the upload itself.
    r = await _upload(it_client, "big.pdf", b"%PDF-1.7\n" + b"x" * (_MAX_BYTES - 8))

    assert r.status_code == 413, r.text
    assert _stored_files(tmp_path) == []


@pytest.mark.story("FIL.D3.US.J2.A1")
async def test_a_document_past_the_limit_is_409(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)
    for _ in range(_MAX_DOCUMENTS):
        assert (await _upload(it_client, "contract.pdf", _CONTRACT)).status_code == 201

    r = await _upload(it_client, "one-too-many.pdf", _CONTRACT)

    assert r.status_code == 409, r.text
    listed = await it_client.get(DOCUMENTS_ENDPOINT)
    assert len(listed.json()["documents"]) == _MAX_DOCUMENTS


@pytest.mark.story("FIL.D3.US.J2.A2")
async def test_the_list_holds_my_documents_newest_first(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)
    first = (await _upload(it_client, "contract.pdf", _CONTRACT)).json()
    second = (await _upload(it_client, "invoice.pdf", _INVOICE)).json()

    r = await it_client.get(DOCUMENTS_ENDPOINT)

    assert r.status_code == 200
    assert r.json() == {"documents": [second, first]}


@pytest.mark.story("FIL.D3.US.J2.A3")
async def test_a_download_is_the_same_bytes_sent_as_an_attachment(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)
    uploaded = (await _upload(it_client, "Employment Contract.pdf", _CONTRACT)).json()

    r = await it_client.get(uploaded["download_url"])

    assert r.status_code == 200
    assert r.content == _CONTRACT
    assert r.headers["content-type"] == "application/pdf"
    # Saved, never shown in the app's own pages, and never second-guessed by the browser
    # (Decision 14).
    assert r.headers["content-disposition"] == 'attachment; filename="Employment-Contract.pdf"'
    assert r.headers["x-content-type-options"] == "nosniff"


@pytest.mark.story("FIL.D3.US.J2.A3")
async def test_a_download_with_a_non_ascii_name_is_named_in_utf_8(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # A header can carry only plain ASCII, so a name such as "résumé" goes in RFC 6266's filename*
    # form, as Starlette's own FileResponse sends it.
    await _log_in_new_user(it_client, it_session, it_user_service)
    uploaded = (await _upload(it_client, "résumé 2026.pdf", _INVOICE)).json()

    r = await it_client.get(uploaded["download_url"])

    assert r.headers["content-disposition"] == "attachment; filename*=utf-8''r%C3%A9sum%C3%A9-2026.pdf"


@pytest.mark.story("FIL.D3.US.J2.A4")
async def test_a_deleted_document_is_gone_from_the_list_and_from_storage(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)
    uploaded = (await _upload(it_client, "contract.pdf", _CONTRACT)).json()
    assert len(_stored_files(tmp_path)) == 1

    r = await it_client.delete(f"{DOCUMENTS_ENDPOINT}{uploaded['id']}/")

    assert r.status_code == 204
    assert (await it_client.get(DOCUMENTS_ENDPOINT)).json() == {"documents": []}
    assert (await it_client.get(uploaded["download_url"])).status_code == 404
    assert _stored_files(tmp_path) == []


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_someone_elses_document_is_404_to_download_and_to_delete(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)
    owners = (await _upload(it_client, "contract.pdf", _CONTRACT)).json()
    # The owner logs out, and someone else logs in on the same client (the app refuses a login while
    # already logged in).
    assert (await it_client.delete(LOG_OUT_ENDPOINT)).status_code == 204
    await _log_in_new_user(it_client, it_session, it_user_service)

    download = await it_client.get(owners["download_url"])
    delete = await it_client.delete(f"{DOCUMENTS_ENDPOINT}{owners['id']}/")

    # Not found, the same as an id that never existed: never 403, which would say it's there.
    assert download.status_code == 404
    assert delete.status_code == 404
    assert (await it_client.get(DOCUMENTS_ENDPOINT)).json() == {"documents": []}


@pytest.mark.story("FIL.D3.US.J2.A2")
async def test_without_logging_in_every_route_is_401(it_client: httpx2.AsyncClient) -> None:
    assert (await it_client.get(DOCUMENTS_ENDPOINT)).status_code == 401
    assert (await _upload(it_client, "contract.pdf", _CONTRACT)).status_code == 401


@pytest.mark.story("FIL.D5.AT.J2.A2")
async def test_an_upload_without_the_csrf_token_is_403(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    # A page on another site can make a logged-in browser send the form, cookie included, but can't
    # read the token to put in the header (docs/plans/17-security.md, Step 2c).
    await _log_in_new_user(it_client, it_session, it_user_service)
    del it_client.headers[CSRF_HEADER]

    r = await _upload(it_client, "contract.pdf", _CONTRACT)

    assert r.status_code == 403, r.text
    assert _stored_files(tmp_path) == []


@pytest.mark.story("FIL.D3.US.J2.A1")
@pytest.mark.story("FIL.D3.US.J2.A2")
@pytest.mark.story("FIL.D3.US.J2.A3")
@pytest.mark.story("FIL.D3.US.J2.A4")
async def test_journey_upload_list_download_delete(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # The whole journey through the real stack (AGENTS.md Clause 8.5(c)): what was uploaded comes
    # back byte for byte, with the fingerprint the upload reported, and then it's gone.
    await _log_in_new_user(it_client, it_session, it_user_service)

    uploaded = (await _upload(it_client, "contract.pdf", _CONTRACT)).json()
    listed = (await it_client.get(DOCUMENTS_ENDPOINT)).json()
    downloaded = await it_client.get(uploaded["download_url"])
    deleted = await it_client.delete(f"{DOCUMENTS_ENDPOINT}{uploaded['id']}/")

    assert listed == {"documents": [uploaded]}
    assert hashlib.sha256(downloaded.content).hexdigest() == uploaded["sha256"]
    assert deleted.status_code == 204
    assert (await it_client.get(DOCUMENTS_ENDPOINT)).json() == {"documents": []}
