"""
My profile picture (docs/plans/12-file-storage.md, Step 7; Decision 26; FIL.D1.US.J1.A1, A3):

    POST   /api/v1/account/images/              UploadMyImage
    DELETE /api/v1/account/images/{image_id}/   DeleteMyImage

There is no route that lists images on their own: a user's picture is read through the `images`
field of their own profile (GET /api/v1/account/profile/). An upload is a multipart form with one
field, `file`; the type the browser claims for it is ignored, and the app decides it from the
bytes (Decision 13). Both routes need the CSRF token like every write (FIL.D5.AT.J2.A2).
"""

from datetime import datetime
from inspect import getdoc
from typing import Annotated
from uuid import UUID

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends, File, UploadFile, status
from fastapi.security import APIKeyCookie
from pydantic import BaseModel
from starlette.responses import Response

from app.base.core.commands.delete_my_image import DeleteMyImage, DeleteMyImageRequest
from app.base.core.commands.upload_my_image import UploadMyImage, UploadMyImageRequest
from app.base.core.common.file_exceptions import FileCountLimitError, FileTooLargeError, UserImageNotFoundError
from app.base.core.common.ports.file_inspector import FileRefusedError
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.outbound.auth_ctx.exceptions import AuthenticationError
from app.base.outbound.exceptions import StorageError


class MyImageSchema(BaseModel):
    """My picture, as the upload answers it and as my profile's `images` field shows it."""

    id: UUID
    # Where anyone may open it (Decision 15): on disk, the app's own files route.
    url: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    position: int
    created_at: datetime


def make_my_images_router(*, cookie_name: str, upload_max_body_bytes: int) -> APIRouter:
    router = make_error_aware_router(on_error=log_info)
    login_required = [Depends(APIKeyCookie(name=cookie_name))]

    @router.post(
        "/images/",
        error_map={
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            # Not a JPEG, PNG or WebP by its own bytes, or too many pixels (FIL.D5.AT.J1.A1, A3).
            FileRefusedError: status.HTTP_400_BAD_REQUEST,
            FileTooLargeError: status.HTTP_413_CONTENT_TOO_LARGE,
            # Already holding a picture: delete it first (Decision 5).
            FileCountLimitError: status.HTTP_409_CONFLICT,
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_201_CREATED,
        dependencies=login_required,
        description=getdoc(UploadMyImage),
        # The largest picture plus the form around it (Decisions 2, 28 and 29), larger than every
        # other route's limit; FastAPI cuts the body off past it (413).
        max_body_size=upload_max_body_bytes,
    )
    @inject
    async def upload_my_image(
        file: Annotated[UploadFile, File(description="A JPEG, PNG or WebP image.")],
        interactor: FromDishka[UploadMyImage],
    ) -> MyImageSchema:
        request = UploadMyImageRequest(filename=file.filename or "", content=await file.read())
        return MyImageSchema(**await interactor.execute(request))

    @router.delete(
        "/images/{image_id}/",
        error_map={
            AuthenticationError: status.HTTP_401_UNAUTHORIZED,
            # Someone else's too, so nobody learns another user's image exists (FIL.D5.AT.J2.A1).
            UserImageNotFoundError: status.HTTP_404_NOT_FOUND,
            StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
        },
        status_code=status.HTTP_204_NO_CONTENT,
        response_class=Response,
        dependencies=login_required,
        description=getdoc(DeleteMyImage),
    )
    @inject
    async def delete_my_image(image_id: UUID, interactor: FromDishka[DeleteMyImage]) -> Response:
        await interactor.execute(DeleteMyImageRequest(image_id=image_id))
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
