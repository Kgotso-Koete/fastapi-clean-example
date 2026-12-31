"""
The FileStorage adapter for AWS S3 and Cloudflare R2 alike, told apart only by settings
(docs/plans/12-file-storage.md, Step 11; Decisions 10, 11, 16 and 19; FIL.D7.OP.J1.A1).

- Two buckets: a key's first part, `public/` or `private/`, picks the bucket, and the rest is the
  object's key in it (Decisions 11 and 27). The public bucket is made readable by the operator (an
  AWS bucket policy, or an R2 custom domain); the private one never is.
- A public file opens at STORAGE_S3_PUBLIC_BASE_URL plus the rest of its key (Decision 15).
- A private download is a presigned link, valid for STORAGE_SIGNED_URL_TTL_S seconds, that the
  download route redirects to after checking who asks (Decision 16).
- boto3 is AWS's own library; its client is thread-safe, so one serves the process, and each call
  runs in a worker thread so the event loop keeps serving (Decision 19).
"""

import asyncio
from typing import Any, ClassVar
from urllib.parse import quote

import boto3
from botocore.config import Config

from app.base.core.common.ports.file_storage import DownloadLink, FileContent, FileStorage
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file_name import StoredFileName


def make_s3_client(*, endpoint_url: str, region: str, access_key_id: str, secret_access_key: str) -> Any:
    """
    One boto3 S3 client for the process. `endpoint_url` is empty for AWS itself and R2's
    `https://<ACCOUNT_ID>.r2.cloudflarestorage.com` for Cloudflare, whose region is `auto`
    (https://developers.cloudflare.com/r2/examples/aws/boto3/). Typed Any: boto3 ships no types.
    """
    config = Config(
        # R2's presigned links need Signature Version 4 (Decision 10); boto3 may otherwise sign
        # with the old version 2 in some regions (its generate_presigned_url page).
        signature_version="s3v4",
        # R2's documentation doesn't say it accepts boto3's newer default checksums, so a checksum
        # goes only where an operation requires one, which AWS and R2 both accept (Decision 19).
        request_checksum_calculation="when_required",
        response_checksum_validation="when_required",
        # On AWS (no endpoint), virtual-hosted addressing ("Addressing style is always virtual",
        # https://docs.aws.amazon.com/botocore/latest/reference/config.html#botocore.config.Config)
        # makes boto3 sign links for the bucket's regional host, `<bucket>.s3.<region>.amazonaws.com`.
        # Its default gives the legacy global host, which answers 400 for a bucket in a region
        # launched after 20 March 2019, such as Cape Town
        # (https://docs.aws.amazon.com/AmazonS3/latest/userguide/VirtualHosting.html#deprecated-global-endpoint;
        # docs/plans/12-file-storage.md, cycle 12e). With an endpoint (R2, LocalStack), boto3's own
        # choice stays: path-style at the endpoint's host, which Decision 40 relies on.
        s3=None if endpoint_url else {"addressing_style": "virtual"},
    )
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url or None,
        region_name=region,
        aws_access_key_id=access_key_id,
        aws_secret_access_key=secret_access_key,
        config=config,
    )


class S3CompatibleFileStorage(FileStorage):
    # S3 deletes at most 1,000 keys per request
    # (https://docs.aws.amazon.com/boto3/latest/reference/services/s3/client/delete_objects.html).
    DELETE_BATCH_SIZE: ClassVar[int] = 1000

    def __init__(
        self,
        *,
        client: Any,
        public_bucket: str,
        private_bucket: str,
        public_base_url: str,
        signed_url_ttl_s: int,
    ) -> None:
        self._client = client
        self._buckets = {StorageVisibility.PUBLIC: public_bucket, StorageVisibility.PRIVATE: private_bucket}
        self._public_base_url = public_base_url.rstrip("/")
        self._signed_url_ttl_s = signed_url_ttl_s

    async def save(
        self,
        key: StorageKey,
        content: bytes,
        content_type: str,
        *,
        download_name: StoredFileName | None = None,
    ) -> None:
        bucket, object_key = self._locate(key)
        # The type and the download name are stored on the object, because the presigned link
        # serves the object as stored (Decision 16; R2 keeps both as "System Metadata" on PutObject).
        extra = {"ContentDisposition": _attachment(download_name.value)} if download_name is not None else {}
        await asyncio.to_thread(
            self._client.put_object, Bucket=bucket, Key=object_key, Body=content, ContentType=content_type, **extra
        )

    async def delete(self, key: StorageKey) -> None:
        bucket, object_key = self._locate(key)
        # S3 answers success for a key that isn't there, so a retry is harmless (Decision 17).
        await asyncio.to_thread(self._client.delete_object, Bucket=bucket, Key=object_key)

    async def delete_owner(self, owner_folder: str) -> None:
        parts = owner_folder.split("/")
        # An empty prefix would match a whole bucket, so the folder must name one owner, part by part.
        if not owner_folder or any(part in {"", ".", ".."} for part in parts):
            raise ValueError("An owner folder must name one owner, such as users/<id>.")
        for bucket in self._buckets.values():
            await asyncio.to_thread(self._delete_prefix, bucket, f"{owner_folder}/")

    def public_url(self, key: StorageKey) -> str:
        bucket_visibility, object_key = self._split(key)
        if bucket_visibility is not StorageVisibility.PUBLIC:
            raise ValueError("A private file has no public link: it is only sent by its download route.")
        return f"{self._public_base_url}/{object_key}"

    async def private_download(self, key: StorageKey) -> FileContent | DownloadLink:
        bucket_visibility, object_key = self._split(key)
        if bucket_visibility is not StorageVisibility.PRIVATE:
            raise ValueError("A public file has no download link: it opens at its public link.")
        # Signing is local work, no request to S3 (boto3's presigned URLs guide).
        url = self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._buckets[StorageVisibility.PRIVATE], "Key": object_key},
            ExpiresIn=self._signed_url_ttl_s,
        )
        return DownloadLink(url=str(url))

    def _delete_prefix(self, bucket: str, prefix: str) -> None:
        # Every key under the prefix, page by page, then deleted in batches (Decision 18).
        paginator = self._client.get_paginator("list_objects_v2")
        pages = paginator.paginate(Bucket=bucket, Prefix=prefix)
        keys = [item["Key"] for page in pages for item in page.get("Contents", [])]
        for start in range(0, len(keys), self.DELETE_BATCH_SIZE):
            batch = keys[start : start + self.DELETE_BATCH_SIZE]
            self._client.delete_objects(
                Bucket=bucket, Delete={"Objects": [{"Key": object_key} for object_key in batch], "Quiet": True}
            )

    def _locate(self, key: StorageKey) -> tuple[str, str]:
        visibility, object_key = self._split(key)
        return self._buckets[visibility], object_key

    @staticmethod
    def _split(key: StorageKey) -> tuple[StorageVisibility, str]:
        # A StorageKey always starts with its visibility and names a file after it (Decision 27).
        visibility, object_key = key.value.split("/", 1)
        return StorageVisibility(visibility), object_key


def _attachment(filename: str) -> str:
    """
    The Content-Disposition a private file is downloaded with: saved as a file, never opened in a
    page. The same form as base's file_download_response (which shared may not import): a plain
    name in quotes, any other percent-encoded in RFC 6266's filename* form. The name is a cleaned
    StoredFileName, so it holds no quote or line break that could end the header.
    """
    quoted = quote(filename)
    if quoted == filename:
        return f'attachment; filename="{filename}"'
    return f"attachment; filename*=utf-8''{quoted}"
