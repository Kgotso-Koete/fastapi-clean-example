"""
A deleted account's files leave with it (docs/plans/12-file-storage.md, Step 10; Decision 18;
FIL.D6.SY.J1.A1), through the real app: a user with a picture and a document deletes their account,
and once the worker has delivered DeleteAccountFiles, nothing of theirs is left in storage.

The test app queues "background" handlers in the outbox, as production does with Celery on, so the
test delivers the queued row with the worker's own code (`_dispatch`), as test_delete_my_account.py
does for the confirmation email. Files go to the test's own temporary folder (it_storage_settings).
"""

import io
from pathlib import Path
from typing import Final

import httpx2
import pytest
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.events.handlers.delete_account_files import DeleteAccountFiles
from app.base.core.common.services.user import UserService
from app.base.main.worker.tasks import _dispatch
from app.base.outbound.adapters.event_serialization import dotted_path
from app.base.outbound.adapters.outbox_message import OutboxMessage
from tests.base.integration.with_infra.account.constants import DELETE_ACCOUNT_ENDPOINT
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.factories import create_raw_password, create_user_with_password

pytestmark = pytest.mark.story("FIL.D6.SY.J1.A1")

_IMAGES_ENDPOINT: Final[str] = "/api/v1/account/images/"
_DOCUMENTS_ENDPOINT: Final[str] = "/api/v1/account/documents/"


def _jpeg() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), "firebrick").save(buffer, format="JPEG")
    return buffer.getvalue()


def _stored_files(root: Path) -> list[Path]:
    # Every file under the storage folder. A plain function: async tests may not touch the disk.
    return [path for path in root.rglob("*") if path.is_file()]


async def test_a_deleted_accounts_picture_and_document_leave_storage(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    user_id, username = user.id_, user.username.value
    await authenticate(it_client, username, password)
    picture = await it_client.post(_IMAGES_ENDPOINT, files={"file": ("me.jpg", _jpeg(), "image/jpeg")})
    document = await it_client.post(
        _DOCUMENTS_ENDPOINT, files={"file": ("contract.pdf", b"%PDF-1.7\n a contract", "application/pdf")}
    )
    assert (picture.status_code, document.status_code) == (201, 201)
    assert len(_stored_files(tmp_path)) == 2

    deleted = await it_client.post(DELETE_ACCOUNT_ENDPOINT, json={"password": password})
    assert deleted.status_code == 204

    # The rows went with the account (ON DELETE CASCADE); the files wait for the handler, queued
    # in the outbox with the deletion itself, so a crash can't lose it.
    assert len(_stored_files(tmp_path)) == 2
    it_session.expire_all()
    rows = list((await it_session.scalars(select(OutboxMessage))).all())
    queued = next(row for row in rows if row.handler_type == dotted_path(DeleteAccountFiles))

    await _dispatch(queued.event_type, queued.handler_type, queued.payload)

    # Both places cleared: the public picture and the private document (Decisions 11 and 27).
    assert _stored_files(tmp_path) == []
    assert not (tmp_path / "public" / "users" / str(user_id)).exists()
    assert not (tmp_path / "private" / "users" / str(user_id)).exists()
