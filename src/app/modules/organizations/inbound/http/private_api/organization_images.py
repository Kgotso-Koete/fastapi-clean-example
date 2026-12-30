"""
An organization's images (docs/plans/12-file-storage.md, Step 8; Decision 26; FIL.D2.OM.J1.A1, A3, A4):

    POST   /organizations/{organization_id}/images/              UploadOrganizationImage   (Admin)
    PUT    /organizations/{organization_id}/images/order/        ReorderOrganizationImages (Admin)
    DELETE /organizations/{organization_id}/images/{image_id}/   DeleteOrganizationImage   (Admin)

There is no route that lists images on their own: they are read through the `images` field of every
answer that returns the organization. An upload is a multipart form with one field, `file`; the
type the browser claims for it is ignored, and the app decides it from the bytes (Decision 13). All
three need the CSRF token like every write (FIL.D5.AT.J2.A2), and the session cookie, which the
organizations router asks for.
"""

from datetime import datetime
from inspect import getdoc
from typing import Annotated, Any, Final
from uuid import UUID

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Body, File, Path, UploadFile
from pydantic import BaseModel, ConfigDict
from starlette import status
from starlette.responses import Response

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.file_exceptions import FileCountLimitError, FileTooLargeError
from app.base.core.common.ports.file_inspector import FileRefusedError
from app.base.inbound.http.errors.callbacks import log_info
from app.base.inbound.http.errors.router import make_error_aware_router
from app.base.inbound.http.errors.rules import HTTP_503_SERVICE_UNAVAILABLE_RULE
from app.base.outbound.auth_ctx.exceptions import AuthenticationError
from app.base.outbound.exceptions import ReaderError, StorageError
from app.modules.organizations.core.commands.delete_organization_image import (
    DeleteOrganizationImage,
    DeleteOrganizationImageRequest,
)
from app.modules.organizations.core.commands.reorder_organization_images import (
    ReorderOrganizationImages,
    ReorderOrganizationImagesRequest,
)
from app.modules.organizations.core.commands.upload_organization_image import (
    UploadOrganizationImage,
    UploadOrganizationImageRequest,
)
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.organization_exceptions import (
    ImageOrderError,
    OrganizationImageNotFoundError,
)

# What every image route can answer besides its own refusals: not logged in, too low a role (a
# Member), not a member at all (404, so the organization's existence isn't revealed), or the
# database or file storage failing.
_COMMON_ERRORS: Final[dict[type[Exception], Any]] = {
    AuthenticationError: status.HTTP_401_UNAUTHORIZED,
    AuthorizationError: status.HTTP_403_FORBIDDEN,
    OrganizationNotFoundError: status.HTTP_404_NOT_FOUND,
    StorageError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
    # MembershipChecker's lookup failing.
    ReaderError: HTTP_503_SERVICE_UNAVAILABLE_RULE,
}


class OrganizationImageSchema(BaseModel):
    """One of an organization's images, as the upload and the reorder answer it."""

    id: UUID
    # Where anyone may open it (Decision 15): on disk, the app's own files route.
    url: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    # Its place in the list; 0 is the logo (Decision 4).
    position: int
    created_at: datetime


class OrganizationImagesSchema(BaseModel):
    """The organization's whole `images` list, in order."""

    images: list[OrganizationImageSchema]


class ReorderOrganizationImagesBody(BaseModel):
    """Every image's id, once each, in the new order; the first becomes the logo."""

    model_config = ConfigDict(frozen=True)

    image_ids: list[UUID]


# A sample request body shown in Swagger (/docs), as update_organization.py gives one: the seeded
# Avengers' three images, yellow moved first to be the logo.
REORDER_ORGANIZATION_IMAGES_EXAMPLES: Final[dict[str, Any]] = {
    "yellow_first": {
        "summary": "Make the third image the logo",
        "value": {
            "image_ids": [
                "f2000000-0000-4000-8000-000000000003",
                "f2000000-0000-4000-8000-000000000001",
                "f2000000-0000-4000-8000-000000000002",
            ]
        },
    },
}


def make_organization_images_router(*, upload_max_body_bytes: int) -> APIRouter:
    router = make_error_aware_router(on_error=log_info)

    @router.post(
        "/{organization_id}/images/",
        error_map={
            **_COMMON_ERRORS,
            # Not a JPEG, PNG or WebP by its own bytes, or too many pixels (FIL.D5.AT.J1.A1, A3).
            FileRefusedError: status.HTTP_400_BAD_REQUEST,
            FileTooLargeError: status.HTTP_413_CONTENT_TOO_LARGE,
            # Already holding ORGANIZATION_IMAGES_MAX images: delete one first (Decision 5).
            FileCountLimitError: status.HTTP_409_CONFLICT,
        },
        status_code=status.HTTP_201_CREATED,
        description=getdoc(UploadOrganizationImage),
        # The largest image plus the form around it (Decisions 2, 28 and 36), larger than every
        # other route's limit; FastAPI cuts the body off past it (413).
        max_body_size=upload_max_body_bytes,
    )
    @inject
    async def upload_organization_image(
        organization_id: Annotated[UUID, Path()],
        file: Annotated[UploadFile, File(description="A JPEG, PNG or WebP image.")],
        interactor: FromDishka[UploadOrganizationImage],
    ) -> OrganizationImageSchema:
        request = UploadOrganizationImageRequest(
            organization_id=organization_id, filename=file.filename or "", content=await file.read()
        )
        return OrganizationImageSchema(**await interactor.execute(request))

    @router.put(
        "/{organization_id}/images/order/",
        error_map={
            **_COMMON_ERRORS,
            # An id left out, repeated or from elsewhere: nothing changes.
            ImageOrderError: status.HTTP_400_BAD_REQUEST,
        },
        status_code=status.HTTP_200_OK,
        description=getdoc(ReorderOrganizationImages),
    )
    @inject
    async def reorder_organization_images(
        organization_id: Annotated[UUID, Path()],
        body: Annotated[ReorderOrganizationImagesBody, Body(openapi_examples=REORDER_ORGANIZATION_IMAGES_EXAMPLES)],
        interactor: FromDishka[ReorderOrganizationImages],
    ) -> OrganizationImagesSchema:
        request = ReorderOrganizationImagesRequest(organization_id=organization_id, image_ids=body.image_ids)
        response = await interactor.execute(request)
        return OrganizationImagesSchema(images=[OrganizationImageSchema(**image) for image in response["images"]])

    @router.delete(
        "/{organization_id}/images/{image_id}/",
        error_map={
            **_COMMON_ERRORS,
            # Another organization's image too, so nobody learns it exists (FIL.D5.AT.J2.A1).
            OrganizationImageNotFoundError: status.HTTP_404_NOT_FOUND,
        },
        status_code=status.HTTP_204_NO_CONTENT,
        response_class=Response,
        description=getdoc(DeleteOrganizationImage),
    )
    @inject
    async def delete_organization_image(
        organization_id: Annotated[UUID, Path()],
        image_id: Annotated[UUID, Path()],
        interactor: FromDishka[DeleteOrganizationImage],
    ) -> Response:
        await interactor.execute(DeleteOrganizationImageRequest(organization_id=organization_id, image_id=image_id))
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
