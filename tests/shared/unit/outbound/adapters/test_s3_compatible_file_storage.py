"""
The S3 adapter, for AWS S3 and Cloudflare R2 alike (docs/plans/12-file-storage.md, Step 11;
Decisions 10, 11, 16 and 19; FIL.D7.OP.J1.A1), tested against moto's stand-in S3, which intercepts
boto3 inside this process: no cloud account, no server, no container (Decision 19).

The same cases as the disk adapter's tests, where both backends do the same thing. They differ in
one: a private download here is a short-lived link to redirect to, never the bytes (Decision 16).
"""

from collections.abc import Iterator
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from moto import mock_aws

from app.base.core.common.ports.file_storage import DownloadLink
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.shared.outbound.adapters.s3_compatible_file_storage import S3CompatibleFileStorage, make_s3_client

pytestmark = pytest.mark.story("FIL.D7.OP.J1.A1")

PUBLIC_BUCKET = "example-public"
PRIVATE_BUCKET = "example-private"
PUBLIC_BASE_URL = "https://files.example.com"

TONY = "users/e0000000-0000-4000-8000-000000000012"
NATASHA = "users/e0000000-0000-4000-8000-000000000013"
TONY_PICTURE = StorageKey(f"public/{TONY}/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg")
TONY_DOCUMENT = StorageKey(f"private/{TONY}/documents/Q8wErTy1UiOp2AsDf3GhJk4L.pdf")
NATASHA_CONTRACT = StorageKey(f"private/{NATASHA}/documents/Mw4Tq9Zc1RbXk7Ls2Hd8Vn0e.pdf")

PDF_BYTES = b"%PDF-1.7\n a tiny stand-in for a real document"
JPEG_BYTES = b"\xff\xd8\xff\xe0 a tiny stand-in for a real picture"


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    # moto asks for dummy keys and a client made after its mock starts (its getting-started page).
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with mock_aws():
        # AWS itself: no endpoint, as STORAGE_S3_ENDPOINT_URL left empty means.
        s3 = make_s3_client(endpoint_url="", region="us-east-1", access_key_id="testing", secret_access_key="testing")
        s3.create_bucket(Bucket=PUBLIC_BUCKET)
        s3.create_bucket(Bucket=PRIVATE_BUCKET)
        yield s3


@pytest.fixture
def storage(client: Any) -> S3CompatibleFileStorage:
    return S3CompatibleFileStorage(
        client=client,
        public_bucket=PUBLIC_BUCKET,
        private_bucket=PRIVATE_BUCKET,
        public_base_url=PUBLIC_BASE_URL,
        signed_url_ttl_s=60,
    )


def keys_in(client: Any, bucket: str) -> list[str]:
    return sorted(item["Key"] for item in client.list_objects_v2(Bucket=bucket).get("Contents", []))


def test_the_client_signs_with_version_4_and_sends_checksums_only_where_required(client: Any) -> None:
    # R2's presigned links need Signature Version 4 (Decision 10), and R2's documentation doesn't
    # say it accepts boto3's newer default checksums, so they go only where an operation requires
    # one (Decision 19; Step 11's documentation notes).
    config = client.meta.config
    assert config.signature_version == "s3v4"
    assert (config.request_checksum_calculation, config.response_checksum_validation) == (
        "when_required",
        "when_required",
    )


@pytest.mark.story("FIL.D7.OP.J1.A2")
async def test_each_file_lands_in_its_visibilitys_bucket_at_the_rest_of_its_key(
    storage: S3CompatibleFileStorage, client: Any
) -> None:
    # The key's first part picks the bucket; the rest is the object's key in it (Decision 27).
    await storage.save(TONY_PICTURE, JPEG_BYTES, "image/jpeg")
    await storage.save(NATASHA_CONTRACT, PDF_BYTES, "application/pdf")

    assert keys_in(client, PUBLIC_BUCKET) == [TONY_PICTURE.value.removeprefix("public/")]
    assert keys_in(client, PRIVATE_BUCKET) == [NATASHA_CONTRACT.value.removeprefix("private/")]
    stored = client.get_object(Bucket=PRIVATE_BUCKET, Key=NATASHA_CONTRACT.value.removeprefix("private/"))
    assert stored["Body"].read() == PDF_BYTES


@pytest.mark.story("FIL.D3.US.J2.A3")
async def test_a_private_file_keeps_its_type_and_download_name_on_the_object(
    storage: S3CompatibleFileStorage, client: Any
) -> None:
    # The presigned link serves the object as stored, so the type and the attachment header are
    # stored with it at upload (Decision 16): a browser saves it, never opens it as a page.
    await storage.save(
        NATASHA_CONTRACT, PDF_BYTES, "application/pdf", download_name=StoredFileName("employment-contract.pdf")
    )

    head = client.head_object(Bucket=PRIVATE_BUCKET, Key=NATASHA_CONTRACT.value.removeprefix("private/"))
    assert head["ContentType"] == "application/pdf"
    assert head["ContentDisposition"] == 'attachment; filename="employment-contract.pdf"'


@pytest.mark.story("FIL.D3.US.J2.A4")
async def test_delete_removes_the_file_and_a_missing_one_is_no_error(
    storage: S3CompatibleFileStorage, client: Any
) -> None:
    await storage.save(NATASHA_CONTRACT, PDF_BYTES, "application/pdf")

    await storage.delete(NATASHA_CONTRACT)
    # A file is deleted after its row is (Decision 17), so a retry must not fail.
    await storage.delete(NATASHA_CONTRACT)

    assert keys_in(client, PRIVATE_BUCKET) == []


@pytest.mark.story("FIL.D6.SY.J1.A1")
async def test_delete_owner_empties_the_owners_folder_in_both_buckets_and_nobody_elses(
    storage: S3CompatibleFileStorage, client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # S3 deletes at most 1,000 keys per request (boto3's delete_objects page); a batch of 2 here
    # proves several requests are made when an owner holds more than one batch.
    monkeypatch.setattr(S3CompatibleFileStorage, "DELETE_BATCH_SIZE", 2)
    await storage.save(TONY_PICTURE, JPEG_BYTES, "image/jpeg")
    for n in range(5):
        await storage.save(StorageKey(f"private/{TONY}/documents/document-{n}.pdf"), PDF_BYTES, "application/pdf")
    await storage.save(NATASHA_CONTRACT, PDF_BYTES, "application/pdf")

    await storage.delete_owner(TONY)

    assert keys_in(client, PUBLIC_BUCKET) == []
    assert keys_in(client, PRIVATE_BUCKET) == [NATASHA_CONTRACT.value.removeprefix("private/")]


@pytest.mark.story("FIL.D6.SY.J1.A1")
async def test_delete_owner_of_an_owner_with_no_files_does_nothing(storage: S3CompatibleFileStorage) -> None:
    await storage.delete_owner(TONY)


@pytest.mark.story("FIL.D5.AT.J1.A2")
@pytest.mark.parametrize("owner_folder", ["", "users/../..", "users//x", "."])
async def test_delete_owner_refuses_a_folder_that_names_no_single_owner(
    storage: S3CompatibleFileStorage, client: Any, owner_folder: str
) -> None:
    # An empty prefix would list a whole bucket, so a folder must name an owner, part by part.
    await storage.save(NATASHA_CONTRACT, PDF_BYTES, "application/pdf")

    with pytest.raises(ValueError, match="owner"):
        await storage.delete_owner(owner_folder)

    assert keys_in(client, PRIVATE_BUCKET) == [NATASHA_CONTRACT.value.removeprefix("private/")]


@pytest.mark.story("FIL.D1.US.J1.A1")
def test_a_public_files_link_is_the_public_base_url_and_the_rest_of_its_key(
    storage: S3CompatibleFileStorage,
) -> None:
    # STORAGE_S3_PUBLIC_BASE_URL plus the key after `public/` (Decision 15): an R2 custom domain,
    # CloudFront, or the bucket's own address.
    assert storage.public_url(TONY_PICTURE) == f"{PUBLIC_BASE_URL}/{TONY}/images/kq3V8sXw0bTzRm1aPj2LfY9c.jpg"


@pytest.mark.story("FIL.D5.AT.J2.A1")
def test_a_private_file_has_no_public_link(storage: S3CompatibleFileStorage) -> None:
    with pytest.raises(ValueError, match="private"):
        storage.public_url(NATASHA_CONTRACT)


@pytest.mark.story("FIL.D3.US.J2.A3")
async def test_a_private_download_is_a_version_4_link_to_the_private_bucket_valid_60_seconds(
    storage: S3CompatibleFileStorage,
) -> None:
    # moto's S3 page says nothing about fetching presigned links, so the link's own parts are
    # checked: where it points, how it is signed and how long it lasts (Decision 16).
    await storage.save(NATASHA_CONTRACT, PDF_BYTES, "application/pdf")

    download = await storage.private_download(NATASHA_CONTRACT)

    assert isinstance(download, DownloadLink)
    link = urlsplit(download.url)
    query = parse_qs(link.query)
    assert PRIVATE_BUCKET in f"{link.netloc}{link.path}"
    assert link.path.endswith(NATASHA_CONTRACT.value.removeprefix("private/"))
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert query["X-Amz-Expires"] == ["60"]


@pytest.mark.story("FIL.D3.US.J2.A3")
async def test_with_an_endpoint_a_download_link_is_path_style_at_the_endpoints_own_host() -> None:
    # With an endpoint (LocalStack in development, R2), the link keeps the endpoint's host and puts
    # the bucket in the path (docs/plans/12-file-storage.md, Decision 40). A presigned link is signed
    # for its host, and inside Docker only that one name is given to LocalStack; a bucket-named
    # subdomain would reach nothing there. Signing is local work, so no S3 stand-in is needed.
    client = make_s3_client(
        endpoint_url="http://s3.localhost.localstack.cloud:4566",
        region="us-east-1",
        access_key_id="test",
        secret_access_key="test",
    )
    storage = S3CompatibleFileStorage(
        client=client,
        public_bucket=PUBLIC_BUCKET,
        private_bucket=PRIVATE_BUCKET,
        public_base_url=PUBLIC_BASE_URL,
        signed_url_ttl_s=60,
    )

    download = await storage.private_download(NATASHA_CONTRACT)

    assert isinstance(download, DownloadLink)
    link = urlsplit(download.url)
    assert link.netloc == "s3.localhost.localstack.cloud:4566"
    assert link.path == f"/{PRIVATE_BUCKET}/{NATASHA_CONTRACT.value.removeprefix('private/')}"


@pytest.mark.story("FIL.D3.US.J2.A3")
async def test_on_aws_a_download_link_uses_the_buckets_regional_host() -> None:
    # On AWS (no endpoint), the link must name the bucket's own region in its host. boto3's default
    # gives AWS's legacy global address, `<bucket>.s3.amazonaws.com`, which for a bucket in a region
    # launched after 20 March 2019, such as Cape Town (af-south-1), "returns an HTTP 400 Bad Request
    # error":
    # https://docs.aws.amazon.com/AmazonS3/latest/userguide/VirtualHosting.html#deprecated-global-endpoint
    # Found by the simulated human check 7 on a real af-south-1 bucket (docs/plans/12-file-storage.md,
    # cycle 12e). Signing is local work, so no S3 stand-in is needed.
    client = make_s3_client(endpoint_url="", region="af-south-1", access_key_id="test", secret_access_key="test")
    storage = S3CompatibleFileStorage(
        client=client,
        public_bucket=PUBLIC_BUCKET,
        private_bucket=PRIVATE_BUCKET,
        public_base_url=PUBLIC_BASE_URL,
        signed_url_ttl_s=60,
    )

    download = await storage.private_download(NATASHA_CONTRACT)

    assert isinstance(download, DownloadLink)
    link = urlsplit(download.url)
    assert link.netloc == f"{PRIVATE_BUCKET}.s3.af-south-1.amazonaws.com"
    assert link.path == f"/{NATASHA_CONTRACT.value.removeprefix('private/')}"


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_a_public_file_has_no_private_download(storage: S3CompatibleFileStorage) -> None:
    # Public files are opened at their public link; a download link is for private files only.
    with pytest.raises(ValueError, match="public"):
        await storage.private_download(TONY_PICTURE)
