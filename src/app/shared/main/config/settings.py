"""
shared's settings (docs/plans/16-modular-monolith.md, Step 5 and "What goes where"):
the values its email adapters read. Loading them from the environment stays the
composition root's job, in src/app/base/main/config/loader.py with every other
setting's; this file only says what they are.
"""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel


class EmailSettings(BaseModel):
    USE_CONSOLE: bool = True
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True
    FROM_EMAIL: str = "noreply@example.com"
    FROM_NAME: str = "Clean Example"


class StorageSettings(BaseModel):
    """
    File storage (docs/plans/12-file-storage.md, Step 4; FIL.D7.OP.J1.A1), under the STORAGE_ prefix.

    BACKEND chooses where files live. "local", the default, keeps them in a folder on the server and
    needs nothing but the app (AGENTS.md Clause 6.7). The optional upgrades (Step 11) name their
    provider, so .env says what it means (Decision 41): "aws" (AWS S3), "r2" (Cloudflare R2) or
    "s3-compatible" (any other S3 service, such as the bundled LocalStack). All three use the one S3
    adapter. Anything else is refused at start-up, so a typo can't quietly pick one.

    LOCAL_ROOT is that folder, relative to where the app runs unless absolute: /code/var/storage in
    the containers, the project's own var/storage on the computer, git-ignored either way.

    DOCUMENT_MAX_BYTES and DOCUMENTS_MAX are a user's documents' limits (Decision 6): 10 MiB each,
    10 per user. A larger upload is refused with 413, an eleventh with 409.

    IMAGE_MAX_BYTES is a picture's limit (Decision 6): 5 MiB. A larger upload is refused with 413.

    SIGNED_URL_TTL_S is how long a private download's link works on S3 or R2 (Decision 16): 60
    seconds, so a leaked link is nearly useless.

    The S3_ settings are read only by the three S3 providers (Decisions 10, 11, 15 and 41).
    S3_ENDPOINT_URL is the service's address: none for "aws", which boto3 finds from the region;
    https://<ACCOUNT_ID>.r2.cloudflarestorage.com for "r2"; and the service's own for
    "s3-compatible". S3_REGION is the buckets' region; "r2" always signs for R2's region, "auto".
    The two buckets hold public and private files; S3_PUBLIC_BASE_URL is the address the public
    bucket is served at (an R2 custom domain, CloudFront, or the bucket's own address). The two keys
    go in .secrets. A missing bucket, key, public address or needed endpoint, and an endpoint given
    to "aws", stop start-up (the loader's load_storage_settings).
    """

    BACKEND: Literal["local", "aws", "r2", "s3-compatible"] = "local"
    LOCAL_ROOT: Path = Path("var/storage")
    DOCUMENT_MAX_BYTES: int = 10 * 1024 * 1024
    DOCUMENTS_MAX: int = 10
    IMAGE_MAX_BYTES: int = 5 * 1024 * 1024
    SIGNED_URL_TTL_S: int = 60
    S3_ENDPOINT_URL: str = ""
    S3_REGION: str = "us-east-1"
    S3_PUBLIC_BUCKET: str = ""
    S3_PRIVATE_BUCKET: str = ""
    S3_PUBLIC_BASE_URL: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
