"""
A deleted organization's files leave with it (docs/plans/12-file-storage.md, Step 10; Decision 18;
FIL.D6.SY.J1.A2), through the real app: an Owner deletes an organization holding an image and a
document, and once the worker has delivered DeleteOrganizationFiles, nothing of it is left in
storage.

The test app queues "background" handlers in the outbox, as production does with Celery on, so the
test delivers the queued row with the worker's own code (`_dispatch`). Files go to the test's own
temporary folder (it_storage_settings).
"""

import io
from pathlib import Path

import httpx2
import pytest
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.base.main.worker.tasks import _dispatch
from app.base.outbound.adapters.event_serialization import dotted_path
from app.base.outbound.adapters.outbox_message import OutboxMessage
from app.modules.organizations.core.common.events.handlers.delete_organization_files import DeleteOrganizationFiles
from tests.modules.organizations.integration.with_infra.constants import ORGANIZATIONS_ENDPOINT
from tests.modules.organizations.integration.with_infra.helpers import create_organization_as, new_account

pytestmark = pytest.mark.story("FIL.D6.SY.J1.A2")


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), "royalblue").save(buffer, format="PNG")
    return buffer.getvalue()


def _stored_files(root: Path) -> list[Path]:
    # Every file under the storage folder. A plain function: async tests may not touch the disk.
    return [path for path in root.rglob("*") if path.is_file()]


async def test_a_deleted_organizations_image_and_document_leave_storage(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    image = await it_client.post(
        f"{ORGANIZATIONS_ENDPOINT}{organization_id}/images/", files={"file": ("logo.png", _png(), "image/png")}
    )
    document = await it_client.post(
        f"{ORGANIZATIONS_ENDPOINT}{organization_id}/documents/",
        files={"file": ("charter.pdf", b"%PDF-1.7\n the charter", "application/pdf")},
    )
    assert (image.status_code, document.status_code) == (201, 201)
    assert len(_stored_files(tmp_path)) == 2

    deleted = await it_client.delete(f"{ORGANIZATIONS_ENDPOINT}{organization_id}/")
    assert deleted.status_code == 204

    # The rows went with the organization (ON DELETE CASCADE); the files wait for the handler,
    # queued in the outbox with the deletion itself, so a crash can't lose it.
    assert len(_stored_files(tmp_path)) == 2
    it_session.expire_all()
    rows = list((await it_session.scalars(select(OutboxMessage))).all())
    queued = next(row for row in rows if row.handler_type == dotted_path(DeleteOrganizationFiles))

    await _dispatch(queued.event_type, queued.handler_type, queued.payload)

    # Both places cleared: the public image and the private document (Decisions 11 and 27).
    assert _stored_files(tmp_path) == []
    assert not (tmp_path / "public" / "organizations" / str(organization_id)).exists()
    assert not (tmp_path / "private" / "organizations" / str(organization_id)).exists()
