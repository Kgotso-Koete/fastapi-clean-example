"""
Makes the bundled LocalStack's two buckets, once it is ready (docs/plans/12-file-storage.md, Step 12;
Decisions 39 and 40).

docker-compose.yml mounts this file in LocalStack's /etc/localstack/init/ready.d/, whose scripts run
once LocalStack is ready (https://docs.localstack.cloud/aws/capabilities/config/initialization-hooks/).
The bucket names come from the settings scripts/makefile/docker_env.sh writes, passed in by
docker-compose.yml, so they always match the app's.

Only Python's standard library: the script runs inside LocalStack's container, not the app's. A
bucket is made with S3's CreateBucket, a plain `PUT /<bucket>`; LocalStack checks no signature on
it, since only presigned links are checked (S3_SKIP_SIGNATURE_VALIDATION=0). LocalStack keeps no
files across a recreate, so the buckets are made at every start; one already there (409) is fine.

No bucket policy is set: LocalStack lets anyone read any bucket by default, so a policy would prove
nothing here. Making the real public bucket readable is the operator's step (the file storage wiki
page).
"""

import http.client
import os
import sys

_CREATED = 200
_ALREADY_THERE = 409


def create_bucket(name: str) -> None:
    connection = http.client.HTTPConnection("localhost", 4566, timeout=10)
    try:
        connection.request("PUT", f"/{name}")
        status = connection.getresponse().status
    finally:
        connection.close()
    if status not in {_CREATED, _ALREADY_THERE}:
        raise RuntimeError(f"LocalStack answered {status} when making the bucket {name!r}.")
    # Shown in LocalStack's log (`make logs service=localstack`).
    sys.stdout.write(f"create_buckets.py: the bucket {name!r} is ready.\n")


for setting in ("STORAGE_S3_PUBLIC_BUCKET", "STORAGE_S3_PRIVATE_BUCKET"):
    create_bucket(os.environ[setting])
