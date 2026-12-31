"""
The app's own files route (docs/plans/12-file-storage.md, Decisions 15 and 35; FIL.D1.US.J1.A2):

    GET /files/{key}    a public picture, to anyone, logged in or not

Only the disk backend needs it. On S3 or R2 a picture's link is the bucket's own address, and this
route serves nothing anyone links to. In nginx terms, it is a `location /files/public/` block
serving a folder, with three differences: a key is checked before the disk is touched, only the
three picture types are sent, and a private file is never sent, because PublicFileReader can't read
one (FIL.D5.AT.J2.A1).

Outside /api/v1 on purpose: a picture's link is a file's address, not an API call, the way an
image on a CDN has a plain path.
"""

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, status
from starlette.responses import Response

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.ports.public_file_reader import PublicFileNotFoundError, PublicFileReader
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router

# A key is never reused (Decision 12: each file gets a new random name), so a browser or a proxy may
# keep a picture for a year without asking again. Zulip sends the same header on public files.
PUBLIC_FILE_CACHE_CONTROL = "public, max-age=31536000, immutable"


def make_public_files_router() -> APIRouter:
    router = make_error_aware_router(on_error=log_info)

    @router.get(
        # `:path` lets the key keep its slashes: public/users/<id>/images/<random>.jpg.
        "/files/{key:path}",
        error_map={
            # A private file, a file of another type, or none there (Decision 35).
            PublicFileNotFoundError: status.HTTP_404_NOT_FOUND,
            # A key no stored file could have, such as one with a space or "..": answered like any
            # other missing file, so the answer never describes the key's rules (Decision 12).
            BusinessTypeError: status.HTTP_404_NOT_FOUND,
        },
        response_class=Response,
        description="A public picture, such as a profile picture, by its key. Open to anyone.",
    )
    @inject
    async def get_public_file(key: str, reader: FromDishka[PublicFileReader]) -> Response:
        public_file = await reader.read_public(StorageKey(key))
        return Response(
            content=public_file.content,
            media_type=public_file.content_type,
            headers={
                # Set here as well as by plan 17's security headers, which can be switched off: a
                # browser must trust the type this route sends and never guess another from the
                # bytes (Decision 15).
                "X-Content-Type-Options": "nosniff",
                # The security headers leave a route's own Cache-Control as it is, so this replaces
                # their `no-store` for pictures only.
                "Cache-Control": PUBLIC_FILE_CACHE_CONTROL,
            },
        )

    return router
