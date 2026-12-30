from pathlib import Path

import pytest
from dishka import Provider, Scope, make_async_container, provide

from app.base.core.common.ports.email_sender import EmailSender
from app.base.core.common.ports.file_inspector import FileInspector
from app.base.core.common.ports.file_links import FileLinks
from app.base.core.common.ports.file_storage import DownloadLink, FileLimits, FileStorage
from app.base.core.common.value_objects.storage_key import StorageKey
from app.shared.main.config.settings import EmailSettings, StorageSettings
from app.shared.main.ioc.providers import SharedEmailProvider, SharedFileLinksProvider, SharedStorageProvider
from app.shared.outbound.adapters.console_email_sender import ConsoleEmailSender
from app.shared.outbound.adapters.local_disk_file_storage import LocalDiskFileStorage
from app.shared.outbound.adapters.pillow_file_inspector import PillowFileInspector
from app.shared.outbound.adapters.s3_compatible_file_storage import S3CompatibleFileStorage
from app.shared.outbound.adapters.smtp_email_sender import SmtpEmailSender

# shared's dishka provider (docs/plans/16-modular-monolith.md, Step 5 and "What goes
# where"): one class, listed for the web app, the CLI and the worker, that binds
# base's EmailSender port to an email adapter. Each test builds a tiny real dishka
# container from it, so what is checked is what dishka actually builds.


class _EmailSettingsProvider(Provider):
    """Stands in for the entrypoint, which passes EmailSettings into its container."""

    scope = Scope.APP

    def __init__(self, settings: EmailSettings) -> None:
        super().__init__()
        self._settings = settings

    @provide
    def provide_email_settings(self) -> EmailSettings:
        return self._settings


@pytest.mark.parametrize(
    ("use_console", "adapter_type"),
    [
        pytest.param(True, ConsoleEmailSender, id="use_console_True"),
        pytest.param(False, SmtpEmailSender, id="use_console_False"),
    ],
)
async def test_the_email_sender_follows_use_console(use_console: bool, adapter_type: type[EmailSender]) -> None:
    # The same choice the characterisation test pins at each entrypoint
    # (tests/base/characterisation/main/test_container_bindings.py,
    # test_the_email_sender_follows_use_console): the console adapter writes emails
    # to the log for development, and SMTP sends them for real.
    container = make_async_container(
        SharedEmailProvider(), _EmailSettingsProvider(EmailSettings(USE_CONSOLE=use_console))
    )
    try:
        email_sender = await container.get(EmailSender)
    finally:
        await container.close()

    assert isinstance(email_sender, adapter_type)


# File storage (docs/plans/12-file-storage.md, Step 4): shared binds base's FileStorage and
# FileInspector ports, as it binds EmailSender. Only the disk adapter exists until Step 11.


class _StorageSettingsProvider(Provider):
    """Stands in for the entrypoint, which passes StorageSettings into its container."""

    scope = Scope.APP

    def __init__(self, settings: StorageSettings) -> None:
        super().__init__()
        self._settings = settings

    @provide
    def provide_storage_settings(self) -> StorageSettings:
        return self._settings


@pytest.mark.story("FIL.D7.OP.J1.A1")
async def test_local_storage_keeps_files_in_the_configured_folder(tmp_path: Path) -> None:
    # The setting must really reach the adapter (AGENTS.md Clause 8.3(b)): a file saved through the
    # container's FileStorage lands under the folder STORAGE_LOCAL_ROOT names.
    container = make_async_container(
        SharedStorageProvider(), _StorageSettingsProvider(StorageSettings(BACKEND="local", LOCAL_ROOT=tmp_path))
    )
    key = StorageKey("private/users/e0000000-0000-4000-8000-000000000013/documents/Mw4Tq9Zc1RbXk7Ls2Hd8Vn0e.pdf")
    try:
        file_storage = await container.get(FileStorage)
        await file_storage.save(key, b"%PDF-1.7", "application/pdf")
    finally:
        await container.close()

    assert isinstance(file_storage, LocalDiskFileStorage)
    assert (tmp_path / key.value).read_bytes() == b"%PDF-1.7"


@pytest.mark.story("FIL.D5.AT.J1.A1")
async def test_files_are_inspected_by_pillow() -> None:
    container = make_async_container(SharedStorageProvider(), _StorageSettingsProvider(StorageSettings()))
    try:
        file_inspector = await container.get(FileInspector)
    finally:
        await container.close()

    assert isinstance(file_inspector, PillowFileInspector)


@pytest.mark.story("FIL.D2.OM.J1.A1")
async def test_the_file_limits_are_the_storage_settings(tmp_path: Path) -> None:
    # A module's provider can't read StorageSettings (only base's main/ imports shared), so shared
    # hands the limits on as base's FileLimits (docs/plans/12-file-storage.md, Decision 37). Unusual
    # values, so a default can't pass by accident.
    settings = StorageSettings(IMAGE_MAX_BYTES=111, DOCUMENT_MAX_BYTES=222, DOCUMENTS_MAX=3)
    container = make_async_container(SharedStorageProvider(), _StorageSettingsProvider(settings))
    try:
        file_limits = await container.get(FileLimits)
    finally:
        await container.close()

    assert file_limits == FileLimits(image_max_bytes=111, document_max_bytes=222, documents_max=3)


@pytest.mark.story("FIL.D7.OP.J1.A1")
async def test_storage_backend_r2_builds_the_s3_adapter_with_every_setting_reaching_it() -> None:
    # One setting chooses the backend (docs/plans/12-file-storage.md, Step 11; Decision 41), and the
    # settings must really reach the adapter (AGENTS.md Clause 8.3(b)): the public address in an
    # image's link, the endpoint, the private bucket and the link's lifetime in a download link.
    # Building a client and signing a link are both local work, so no S3 is needed.
    settings = StorageSettings(
        BACKEND="r2",
        S3_ENDPOINT_URL="https://abc123.r2.cloudflarestorage.com",
        # Left at an AWS region on purpose: R2's region is always "auto", whatever this says.
        S3_REGION="eu-west-1",
        S3_PUBLIC_BUCKET="example-public",
        S3_PRIVATE_BUCKET="example-private",
        S3_PUBLIC_BASE_URL="https://files.example.com",
        S3_ACCESS_KEY_ID="example-key-id",
        S3_SECRET_ACCESS_KEY="example-secret",
        SIGNED_URL_TTL_S=90,
    )
    container = make_async_container(
        SharedStorageProvider(), SharedFileLinksProvider(), _StorageSettingsProvider(settings)
    )
    picture = StorageKey("public/users/e0000000-0000-4000-8000-000000000012/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg")
    contract = StorageKey("private/users/e0000000-0000-4000-8000-000000000013/documents/Mw4Tq9Zc1RbXk7Ls2Hd8Vn0e.pdf")
    try:
        file_storage = await container.get(FileStorage)
        file_links = await container.get(FileLinks)
        download = await file_storage.private_download(contract)
    finally:
        await container.close()

    assert isinstance(file_storage, S3CompatibleFileStorage)
    assert isinstance(file_links, S3CompatibleFileStorage)
    assert file_links.public_url(picture) == (
        "https://files.example.com/users/e0000000-0000-4000-8000-000000000012/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg"
    )
    assert isinstance(download, DownloadLink)
    assert download.url.startswith("https://abc123.r2.cloudflarestorage.com/example-private/users/")
    assert "X-Amz-Expires=90" in download.url
    # The link is signed for R2's region, "auto" (https://developers.cloudflare.com/r2/api/s3/api/#bucket-region):
    # it is the third part of the signature's credential, key/date/region/s3/aws4_request.
    assert "%2Fauto%2Fs3%2Faws4_request" in download.url


async def _download_link_for(settings: StorageSettings) -> str:
    container = make_async_container(SharedStorageProvider(), _StorageSettingsProvider(settings))
    contract = StorageKey("private/users/e0000000-0000-4000-8000-000000000013/documents/Mw4Tq9Zc1RbXk7Ls2Hd8Vn0e.pdf")
    try:
        download = await (await container.get(FileStorage)).private_download(contract)
    finally:
        await container.close()
    assert isinstance(download, DownloadLink)
    return download.url


# The buckets, public address and keys every S3 provider needs; each test below names its provider.
_BUCKETS_AND_KEYS = StorageSettings(
    S3_PUBLIC_BUCKET="example-public",
    S3_PRIVATE_BUCKET="example-private",
    S3_PUBLIC_BASE_URL="https://files.example.com",
    S3_ACCESS_KEY_ID="example-key-id",
    S3_SECRET_ACCESS_KEY="example-secret",
)


@pytest.mark.story("FIL.D7.OP.J1.A1")
async def test_storage_backend_aws_signs_for_aws_itself_in_its_region() -> None:
    # No endpoint: boto3 finds AWS's own address for the region (Decision 41).
    url = await _download_link_for(_BUCKETS_AND_KEYS.model_copy(update={"BACKEND": "aws", "S3_REGION": "af-south-1"}))

    assert ".amazonaws.com/" in url
    assert "%2Faf-south-1%2Fs3%2Faws4_request" in url


@pytest.mark.story("FIL.D7.OP.J1.A1")
async def test_storage_backend_s3_compatible_signs_for_its_endpoint_and_region() -> None:
    # Any other S3-compatible service, the bundled LocalStack among them (Decisions 40 and 41).
    url = await _download_link_for(
        _BUCKETS_AND_KEYS.model_copy(
            update={
                "BACKEND": "s3-compatible",
                "S3_ENDPOINT_URL": "http://s3.localhost.localstack.cloud:4566",
                "S3_REGION": "us-east-1",
            }
        )
    )

    assert url.startswith("http://s3.localhost.localstack.cloud:4566/example-private/users/")
    assert "%2Fus-east-1%2Fs3%2Faws4_request" in url
