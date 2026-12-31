"""
The app's own files route exists on disk only (docs/plans/12-file-storage.md, Step 11; Decisions 15
and 35): with STORAGE_BACKEND=s3 a picture opens at the public bucket's address, so the app serves
no /files/ route at all. The app is built with complete S3 settings; nothing here reaches S3, since
building the adapter opens no connection.
"""

import io
from pathlib import Path
from typing import Final

import httpx2
import pytest
from PIL import Image

from app.shared.main.config.settings import StorageSettings

pytestmark = pytest.mark.story("FIL.D7.OP.J1.A1")

_PICTURE_KEY: Final[str] = "public/users/e0000000-0000-4000-8000-000000000012/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg"


@pytest.fixture
def it_storage_settings(tmp_path: Path) -> StorageSettings:
    # Overrides the shared fixture: S3, with every setting it needs, and the same temporary folder
    # as LOCAL_ROOT, so a picture left there by hand proves the route is gone, not the file.
    return StorageSettings(
        BACKEND="aws",
        LOCAL_ROOT=tmp_path,
        S3_PUBLIC_BUCKET="example-public",
        S3_PRIVATE_BUCKET="example-private",
        S3_PUBLIC_BASE_URL="https://files.example.com",
        S3_ACCESS_KEY_ID="example-key-id",
        S3_SECRET_ACCESS_KEY="example-secret",
    )


def _leave_a_picture_in_the_local_folder(root: Path) -> None:
    # A plain function: async tests may not touch the disk.
    path = root / _PICTURE_KEY
    path.parent.mkdir(parents=True)
    buffer = io.BytesIO()
    Image.new("RGB", (120, 80), "red").save(buffer, format="JPEG")
    path.write_bytes(buffer.getvalue())


async def test_on_s3_the_app_serves_no_files_route(it_client: httpx2.AsyncClient, tmp_path: Path) -> None:
    _leave_a_picture_in_the_local_folder(tmp_path)

    served = await it_client.get(f"/files/{_PICTURE_KEY}")
    openapi = (await it_client.get("/openapi.json")).json()

    # On disk this very request answers 200 (test_public_files.py); here nothing answers it.
    assert served.status_code == 404, served.text
    assert "/files/{key}" not in openapi["paths"]
