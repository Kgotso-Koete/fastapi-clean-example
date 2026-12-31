"""
The upload route's own body limit on the real entrypoint (docs/plans/12-file-storage.md, Step 6h;
Decisions 2, 28 and 29; FIL.D5.AT.J1.A3).

Every route keeps plan 17's limit, RATE_LIMIT_MAX_BODY_BYTES (tests/base/integration/with_infra/
main/test_body_size_limit.py proves it on login); only an upload route takes a larger body: the
largest file it accepts, plus room for the form around it. These tests build
make_app_with_public_api, the app docker-entrypoint.sh starts, with small limits so the bodies stay
small: 1 KiB for every route, 4 KiB per document.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Final

import asgi_lifespan
import httpx2
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.base.main.config.settings import AppSettings, RateLimitSettings
from app.base.main.run import UPLOAD_FORM_OVERHEAD_BYTES
from app.base.main.run_public_api import make_app_with_public_api
from app.shared.main.config.settings import StorageSettings
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.csrf import follow_csrf_contract
from tests.base.integration.with_infra.factories import create_raw_password, create_user_with_password

pytestmark = pytest.mark.story("FIL.D5.AT.J1.A3")

DOCUMENTS_ENDPOINT: Final[str] = "/api/v1/account/documents/"

_ROUTE_LIMIT: Final[int] = 1024  # every route's body limit, RATE_LIMIT_MAX_BODY_BYTES
_DOCUMENT_LIMIT: Final[int] = 4096  # the largest document, STORAGE_DOCUMENT_MAX_BYTES
_STARTUP_TIMEOUT_S: Final[int] = 30

_CONTENT_TOO_LARGE_BODY: Final = {
    "code": "HTTP_413_CONTENT_TOO_LARGE",
    "message": "Request body is too large.",
}


def _make_app(tmp_path: Path) -> FastAPI:
    """The real entrypoint, with the test's limits and files in its own temporary folder."""
    return make_app_with_public_api(
        app_settings=AppSettings(DEBUG_MODE=False),
        rate_limit_settings=RateLimitSettings(MAX_BODY_BYTES=_ROUTE_LIMIT),
        storage_settings=StorageSettings(LOCAL_ROOT=tmp_path, DOCUMENT_MAX_BYTES=_DOCUMENT_LIMIT),
    )


@asynccontextmanager
async def _logged_in_client(
    app: FastAPI,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> AsyncIterator[httpx2.AsyncClient]:
    """Starts the app as uvicorn does, and logs a new user in, with a CSRF token, as a frontend does."""
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    async with (
        asgi_lifespan.LifespanManager(app, startup_timeout=_STARTUP_TIMEOUT_S),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url="http://test") as client,
    ):
        await follow_csrf_contract(client)
        await authenticate(client, user.username.value, password)
        yield client


async def test_an_upload_larger_than_every_other_routes_limit_reaches_the_upload_route(
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    # A 2 KiB PDF: twice what any other route accepts, half the document limit (Decision 2).
    pdf = b"%PDF-1.7\n" + b"x" * 2048

    async with _logged_in_client(_make_app(tmp_path), it_session, it_user_service) as client:
        response = await client.post(DOCUMENTS_ENDPOINT, files={"file": ("contract.pdf", pdf, "application/pdf")})

    assert response.status_code == 201, response.text
    assert response.json()["size_bytes"] == len(pdf)


async def test_an_upload_over_the_upload_routes_own_limit_is_413_in_the_apps_shape(
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    # The upload route still has a ceiling: the largest document plus room for the form. One byte of
    # file over it is refused before the body is read, with the app's usual error shape.
    too_large = b"%PDF-1.7\n" + b"x" * (_DOCUMENT_LIMIT + UPLOAD_FORM_OVERHEAD_BYTES)

    async with _logged_in_client(_make_app(tmp_path), it_session, it_user_service) as client:
        response = await client.post(DOCUMENTS_ENDPOINT, files={"file": ("contract.pdf", too_large, "application/pdf")})

    assert response.status_code == 413
    assert response.json() == _CONTENT_TOO_LARGE_BODY
