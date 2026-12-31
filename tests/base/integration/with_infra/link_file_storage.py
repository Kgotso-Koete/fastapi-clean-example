from collections.abc import Sequence

from dishka import Provider, Scope

from app.base.core.common.ports.file_storage import DownloadLink, FileContent, FileStorage
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.common.value_objects.stored_file_name import StoredFileName

# A stand-in storage that answers private downloads with a link, as the S3 adapter does on AWS S3 or
# Cloudflare R2 (docs/plans/12-file-storage.md, Decision 16), so a route's redirect can be tested
# through the real app with no S3 at all. Shared by base's and Organizations' integration tests.


class LinkFileStorage(FileStorage):
    """Keeps saved files in memory, and answers each private download with a signed-looking link."""

    def __init__(self) -> None:
        self.files: dict[StorageKey, bytes] = {}

    async def save(
        self,
        key: StorageKey,
        content: bytes,
        content_type: str,
        *,
        download_name: StoredFileName | None = None,
    ) -> None:
        self.files[key] = content

    async def delete(self, key: StorageKey) -> None:
        self.files.pop(key, None)

    async def delete_owner(self, owner_folder: str) -> None:
        for key in [key for key in self.files if key.value.split("/", 1)[1].startswith(f"{owner_folder}/")]:
            del self.files[key]

    def public_url(self, key: StorageKey) -> str:
        return f"https://public.example/{key.value}"

    async def private_download(self, key: StorageKey) -> FileContent | DownloadLink:
        return DownloadLink(url=link_for(key))


def link_for(key: StorageKey) -> str:
    """The link LinkFileStorage gives for `key`, so a test can expect it exactly."""
    return f"https://private.example/{key.value}?X-Amz-Expires=60"


def link_file_storage_overrides(storage: LinkFileStorage) -> Sequence[Provider]:
    """it_di_overrides that put `storage` in place of the disk adapter."""
    provider = Provider()
    provider.provide(lambda: storage, provides=FileStorage, scope=Scope.APP)
    return (provider,)
