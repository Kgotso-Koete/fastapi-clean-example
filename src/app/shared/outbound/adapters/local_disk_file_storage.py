"""
The default FileStorage adapter: files in a folder on the server, needing nothing but the app
(docs/plans/12-file-storage.md, Decisions 11, 12, 15 and 27; FIL.D7.OP.J1.A1).

A file's key is its path under the folder, so `public/` and `private/` are two folders an
operator can open, each with one folder per owner (FIL.D7.OP.J1.A2). Public files are served
by the app's own `/files/` route; private ones only by their download routes.
"""

import asyncio
import shutil
from pathlib import Path, PurePosixPath
from typing import ClassVar

from app.base.core.common.ports.file_storage import FileContent, FileStorage
from app.base.core.common.ports.public_file_reader import PublicFile, PublicFileNotFoundError, PublicFileReader
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file_name import StoredFileName


class LocalDiskFileStorage(FileStorage, PublicFileReader):
    # The path the app serves public files at (Decision 15): `/files/` plus the key.
    PUBLIC_URL_PREFIX = "/files/"

    # The type each public picture's extension names. The app picked the extension from the type it
    # detected at upload (Decision 12), so it is trusted; the disk keeps no type of its own. Only
    # these three are served (Decision 13): an SVG or a page is never sent from the app's address.
    PUBLIC_TYPES: ClassVar[dict[str, str]] = {
        ".jpg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }

    def __init__(self, *, root: Path) -> None:
        self._root = root

    async def save(
        self,
        key: StorageKey,
        content: bytes,
        content_type: str,
        *,
        download_name: StoredFileName | None = None,
    ) -> None:
        # content_type and download_name aren't needed here: the disk adapter's routes take a
        # file's type and name from its row. The S3 adapter stores both on the object instead.
        path = self._path_inside_root(key.value)
        # File work blocks, so it runs in a worker thread and the event loop keeps serving.
        await asyncio.to_thread(self._write, path, content)

    async def delete(self, key: StorageKey) -> None:
        path = self._path_inside_root(key.value)
        # missing_ok: a file already gone is not an error (Decision 17).
        await asyncio.to_thread(path.unlink, missing_ok=True)

    async def delete_owner(self, owner_folder: str) -> None:
        # Check both places before deleting either, so a bad folder deletes nothing.
        folders = [self._path_inside_root(f"{visibility}/{owner_folder}") for visibility in StorageVisibility]
        for folder in folders:
            # ignore_errors covers an owner with no files there: most have none.
            await asyncio.to_thread(shutil.rmtree, folder, ignore_errors=True)

    def public_url(self, key: StorageKey) -> str:
        if not key.value.startswith(f"{StorageVisibility.PUBLIC}/"):
            raise ValueError("A private file has no public link: it is only sent by its download route.")
        return f"{self.PUBLIC_URL_PREFIX}{key.value}"

    async def private_download(self, key: StorageKey) -> FileContent:
        path = self._path_inside_root(key.value)
        return FileContent(content=await asyncio.to_thread(path.read_bytes))

    async def read_public(self, key: StorageKey) -> PublicFile:
        # The refusal of `private/` lives here, not in the route, so no route can serve a private
        # file through this method, whatever it checks or forgets to (Decision 35).
        if not key.value.startswith(f"{StorageVisibility.PUBLIC}/"):
            raise PublicFileNotFoundError
        content_type = self.PUBLIC_TYPES.get(PurePosixPath(key.value).suffix)
        if content_type is None:
            raise PublicFileNotFoundError
        path = self._path_inside_root(key.value)
        try:
            content = await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError as error:
            raise PublicFileNotFoundError from error
        return PublicFile(content=content, content_type=content_type)

    def _path_inside_root(self, relative: str) -> Path:
        """
        The real path of `relative` under the root, refusing any that leads outside it. A
        StorageKey already refuses "..", so this is the second line of defence: it resolves
        links too, as Zulip's assert_is_local_storage_path does, so a folder inside the root
        that links elsewhere can't carry a file out (FIL.D5.AT.J1.A2).
        """
        root = self._root.resolve()
        path = (root / relative).resolve()
        if not path.is_relative_to(root):
            raise ValueError("A storage path must not lead outside the storage folder.")
        return path

    @staticmethod
    def _write(path: Path, content: bytes) -> None:
        # Each owner's folder is made the first time it gets a file. write_bytes creates the file
        # readable and writable, never executable (OWASP: least privilege).
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
