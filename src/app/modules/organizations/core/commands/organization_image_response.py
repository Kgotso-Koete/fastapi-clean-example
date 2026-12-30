from datetime import datetime
from typing import TypedDict
from uuid import UUID

from app.base.core.common.ports.file_links import FileLinks
from app.modules.organizations.core.common.entities.organization import Organization
from app.modules.organizations.core.common.entities.organization_image import OrganizationImage


class OrganizationImageResponse(TypedDict):
    """
    One image's fields, as the upload, the reorder and the update answer them
    (docs/plans/12-file-storage.md, "What the API returns"): the same fields as a user's picture.
    Never its storage key, but its link, which comes from the storage port (Decision 9).
    """

    id: UUID
    url: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    width: int | None
    height: int | None
    position: int
    created_at: datetime


def organization_image_response(
    organization: Organization, image: OrganizationImage, file_links: FileLinks
) -> OrganizationImageResponse:
    """
    `image`'s fields, with its link and its place in `organization`'s list (0 is the logo). Only the
    link is needed, so it asks for the read-only FileLinks (Decision 34); the upload and the reorder
    pass their FileStorage, which has the same `public_url`.
    """
    stored_file = image.stored_file
    return OrganizationImageResponse(
        id=image.id_,
        url=file_links.public_url(stored_file.storage_key),
        filename=stored_file.filename.value,
        content_type=stored_file.content_type,
        size_bytes=stored_file.size_bytes,
        sha256=stored_file.sha256,
        width=stored_file.width,
        height=stored_file.height,
        position=organization.images.index(image),
        created_at=image.created_at.value,
    )
