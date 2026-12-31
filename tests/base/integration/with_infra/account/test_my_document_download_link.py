"""
My document's download on S3 or R2 (docs/plans/12-file-storage.md, Step 11; Decision 16): the route
checks who asks, as on disk, then redirects (307) to the short-lived link the storage gives, instead
of sending the bytes itself. LinkFileStorage stands in for the S3 adapter, so the redirect is tested
through the real app with no S3.
"""

from collections.abc import Sequence
from typing import Final

import httpx2
import pytest
from dishka import Provider
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.storage_key import StorageKey
from tests.base.integration.with_infra.account.constants import LOG_OUT_ENDPOINT
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.factories import create_raw_password, create_user_with_password
from tests.base.integration.with_infra.link_file_storage import (
    LinkFileStorage,
    link_file_storage_overrides,
    link_for,
)

_DOCUMENTS_ENDPOINT: Final[str] = "/api/v1/account/documents/"


@pytest.fixture
def it_link_storage() -> LinkFileStorage:
    return LinkFileStorage()


@pytest.fixture
def it_di_overrides(it_link_storage: LinkFileStorage) -> Sequence[Provider]:
    return link_file_storage_overrides(it_link_storage)


async def _log_in_new_user(
    it_client: httpx2.AsyncClient, it_session: AsyncSession, it_user_service: UserService
) -> None:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    await authenticate(it_client, user.username.value, password)


@pytest.mark.story("FIL.D3.US.J2.A3")
async def test_my_download_redirects_to_the_storages_short_lived_link(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_link_storage: LinkFileStorage,
) -> None:
    await _log_in_new_user(it_client, it_session, it_user_service)
    uploaded = await it_client.post(
        _DOCUMENTS_ENDPOINT, files={"file": ("contract.pdf", b"%PDF-1.7\n a contract", "application/pdf")}
    )
    assert uploaded.status_code == 201, uploaded.text
    [key] = it_link_storage.files

    r = await it_client.get(uploaded.json()["download_url"])

    # 307: the browser repeats the same GET at the link, which is valid for 60 seconds (Decision 16).
    assert r.status_code == 307, r.text
    assert r.headers["location"] == link_for(key)


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_someone_elses_document_is_404_and_no_link_is_given(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    it_link_storage: LinkFileStorage,
) -> None:
    # The owner is checked before any link is made, so a link never reaches anyone else.
    await _log_in_new_user(it_client, it_session, it_user_service)
    uploaded = await it_client.post(
        _DOCUMENTS_ENDPOINT, files={"file": ("contract.pdf", b"%PDF-1.7\n a contract", "application/pdf")}
    )
    assert uploaded.status_code == 201, uploaded.text
    assert (await it_client.delete(LOG_OUT_ENDPOINT)).status_code == 204
    await _log_in_new_user(it_client, it_session, it_user_service)

    r = await it_client.get(uploaded.json()["download_url"])

    assert r.status_code == 404
    assert "location" not in r.headers
    assert all(isinstance(key, StorageKey) for key in it_link_storage.files)
