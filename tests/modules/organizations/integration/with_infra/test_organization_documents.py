"""
An organization's documents through the real app (docs/plans/12-file-storage.md, Step 9):

    GET    .../documents/                          ListOrganizationDocuments    (Member)
    POST   .../documents/                          UploadOrganizationDocument   (Admin)
    GET    .../documents/{document_id}/download/   DownloadOrganizationDocument (Member)
    DELETE .../documents/{document_id}/            DeleteOrganizationDocument   (Admin)

where ... is /api/v1/organizations/{organization_id}.

Files go to each test's own temporary folder (it_storage_settings), with small limits so the
bodies stay small: 1 KiB per document, 2 documents per organization.
"""

import hashlib
from pathlib import Path
from typing import Any, Final
from uuid import UUID

import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.shared.main.config.settings import StorageSettings
from tests.base.integration.with_infra.csrf import CSRF_HEADER
from tests.modules.organizations.integration.with_infra.constants import ORGANIZATIONS_ENDPOINT
from tests.modules.organizations.integration.with_infra.helpers import (
    Account,
    add_membership,
    create_organization_as,
    log_in,
    new_account,
)

_MAX_BYTES: Final[int] = 1024
_MAX_DOCUMENTS: Final[int] = 2

_CHARTER: Final[bytes] = b"%PDF-1.7\n the Avengers' charter"
_MINUTES: Final[bytes] = b"%PDF-1.7\n the minutes of the last meeting"


@pytest.fixture
def it_storage_settings(tmp_path: Path) -> StorageSettings:
    # Overrides the shared fixture: the same temporary folder, smaller limits.
    return StorageSettings(LOCAL_ROOT=tmp_path, DOCUMENT_MAX_BYTES=_MAX_BYTES, DOCUMENTS_MAX=_MAX_DOCUMENTS)


def _documents_url(organization_id: UUID) -> str:
    return f"{ORGANIZATIONS_ENDPOINT}{organization_id}/documents/"


def _download_url(organization_id: UUID, document_id: str) -> str:
    return f"{_documents_url(organization_id)}{document_id}/download/"


def _stored_files(root: Path) -> list[Path]:
    # Every file under the storage folder. A plain function: async tests may not touch the disk.
    return [path for path in root.rglob("*") if path.is_file()]


async def _upload(
    it_client: httpx2.AsyncClient, organization_id: UUID, filename: str, content: bytes
) -> httpx2.Response:
    # One multipart field, "file". The claimed type is ignored: the app checks the bytes.
    return await it_client.post(_documents_url(organization_id), files={"file": (filename, content, "text/plain")})


async def _avengers_with_an_admin_and_a_member(
    it_client: httpx2.AsyncClient, it_session: AsyncSession, it_user_service: UserService
) -> tuple[UUID, Account, Account]:
    # The owner creates the Avengers; natasha is an Admin, peter a Member. Leaves the owner logged in.
    owner = await new_account(it_session, it_user_service)
    admin = await new_account(it_session, it_user_service)
    member = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    await add_membership(it_session, organization_id, admin, OrganizationRole.ADMIN)
    await add_membership(it_session, organization_id, member, OrganizationRole.MEMBER)
    return organization_id, admin, member


@pytest.mark.story("FIL.D4.OM.J2.A1")
@pytest.mark.story("FIL.D4.OM.J2.A2")
@pytest.mark.story("FIL.D4.OM.J2.A3")
async def test_an_admin_uploads_a_member_downloads_the_same_bytes_and_the_admin_deletes_it(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    # The journey (AGENTS.md Clause 8.5(c)): upload, list, download, a Member can't delete, delete.
    organization_id, admin, member = await _avengers_with_an_admin_and_a_member(it_client, it_session, it_user_service)

    await log_in(it_client, admin)
    uploaded = await _upload(it_client, organization_id, "Avengers Charter.pdf", _CHARTER)
    assert uploaded.status_code == 201, uploaded.text
    body: dict[str, Any] = uploaded.json()
    assert body["filename"] == "Avengers-Charter.pdf"
    assert body["sha256"] == hashlib.sha256(_CHARTER).hexdigest()
    assert body["uploaded_by_user_id"] == str(admin.user_id)
    assert body["download_url"] == _download_url(organization_id, body["id"])
    assert "storage_key" not in body  # Decision 9

    await log_in(it_client, member)
    listed = await it_client.get(_documents_url(organization_id))
    downloaded = await it_client.get(body["download_url"])
    as_member = await it_client.delete(f"{_documents_url(organization_id)}{body['id']}/")

    assert listed.status_code == 200
    assert listed.json() == {"documents": [body]}
    # Byte for byte, always as a download, never sniffed into something else (Decision 14).
    assert (downloaded.status_code, downloaded.content) == (200, _CHARTER)
    assert downloaded.headers["content-disposition"].startswith("attachment")
    assert downloaded.headers["x-content-type-options"] == "nosniff"
    # Only an Owner or Admin deletes, for now (Decision 7).
    assert as_member.status_code == 403

    await log_in(it_client, admin)
    deleted = await it_client.delete(f"{_documents_url(organization_id)}{body['id']}/")

    assert deleted.status_code == 204
    assert (await it_client.get(_documents_url(organization_id))).json() == {"documents": []}
    assert _stored_files(tmp_path) == []


@pytest.mark.story("FIL.D4.OM.J2.A1")
@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_a_member_cant_upload_and_an_outsider_gets_404_on_every_route(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    organization_id, admin, member = await _avengers_with_an_admin_and_a_member(it_client, it_session, it_user_service)
    outsider = await new_account(it_session, it_user_service)
    await log_in(it_client, admin)
    charter = (await _upload(it_client, organization_id, "charter.pdf", _CHARTER)).json()

    await log_in(it_client, member)
    member_upload = await _upload(it_client, organization_id, "minutes.pdf", _MINUTES)
    await log_in(it_client, outsider)
    outsider_answers = [
        (await it_client.get(_documents_url(organization_id))).status_code,
        (await _upload(it_client, organization_id, "minutes.pdf", _MINUTES)).status_code,
        (await it_client.get(charter["download_url"])).status_code,
        (await it_client.delete(f"{_documents_url(organization_id)}{charter['id']}/")).status_code,
    ]

    assert member_upload.status_code == 403
    # 404, as for every organization route, so an outsider learns nothing (ORG.D1.US.J2.A1).
    assert outsider_answers == [404, 404, 404, 404]
    assert len(_stored_files(tmp_path)) == 1


@pytest.mark.story("FIL.D5.AT.J1.A1")
@pytest.mark.story("FIL.D5.AT.J1.A3")
@pytest.mark.story("FIL.D4.OM.J2.A1")
async def test_a_disguised_file_is_400_an_oversized_one_413_and_one_too_many_409(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)

    # An HTML page named like a PDF: its name and claimed type say PDF, its bytes don't.
    disguised = await _upload(it_client, organization_id, "charter.pdf", b"<html><script>alert(1)</script></html>")
    # One byte over STORAGE_DOCUMENT_MAX_BYTES, inside the route's body limit (the file plus the
    # form's room), so the upload refuses it before reading it.
    oversized = await _upload(it_client, organization_id, "huge.pdf", b"%PDF-" + b"x" * _MAX_BYTES)
    assert (disguised.status_code, oversized.status_code) == (400, 413)
    assert _stored_files(tmp_path) == []

    for name, content in (("charter.pdf", _CHARTER), ("minutes.pdf", _MINUTES)):
        assert (await _upload(it_client, organization_id, name, content)).status_code == 201
    one_too_many = await _upload(it_client, organization_id, "extra.pdf", b"%PDF-1.7\n one too many")

    assert one_too_many.status_code == 409, one_too_many.text
    assert len(_stored_files(tmp_path)) == _MAX_DOCUMENTS


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_another_organizations_document_is_404_and_stays(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    # Decision 1's cross-organization test: the owner of both asks for an X-Men document under the
    # Avengers. Only the Avengers' own documents are searched, so it looks as if it doesn't exist.
    owner = await new_account(it_session, it_user_service)
    x_men_id = await create_organization_as(it_client, owner)
    x_men_document = (await _upload(it_client, x_men_id, "roster.pdf", _CHARTER)).json()
    avengers_id = await create_organization_as(it_client, owner)

    downloaded = await it_client.get(_download_url(avengers_id, x_men_document["id"]))
    deleted = await it_client.delete(f"{_documents_url(avengers_id)}{x_men_document['id']}/")

    assert (downloaded.status_code, deleted.status_code) == (404, 404)
    assert len(_stored_files(tmp_path)) == 1
    assert (await it_client.get(x_men_document["download_url"])).content == _CHARTER


@pytest.mark.story("FIL.D5.AT.J2.A2")
async def test_an_upload_without_the_csrf_token_is_403(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    del it_client.headers[CSRF_HEADER]

    r = await _upload(it_client, organization_id, "charter.pdf", _CHARTER)

    assert r.status_code == 403, r.text
    assert _stored_files(tmp_path) == []
