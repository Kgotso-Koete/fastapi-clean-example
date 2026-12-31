from app.base.core.common.ports.file_links import FileLinks
from app.base.core.common.value_objects.storage_key import StorageKey
from app.modules.organizations.core.queries.ports.organization_reader import (
    ListMyOrganizationsQm,
    OrganizationImageQm,
    OrganizationQm,
    OrganizationReader,
    StoredOrganizationImageQm,
)


async def with_images(
    page: ListMyOrganizationsQm,
    organization_reader: OrganizationReader,
    file_links: FileLinks,
) -> ListMyOrganizationsQm:
    """
    `page` with each organization's `images` filled in (docs/plans/12-file-storage.md, Decisions 26
    and 38), for every query that answers a page of organizations: the list, its `/public` twin and
    search.

    Whatever found the organizations (the list's SQL, Postgres search or Elasticsearch search), none
    reads images, so this asks for the whole page's images in one read, then turns each storage key
    into a link through the read-only FileLinks port (Decision 34).
    """
    stored = await organization_reader.images_for([organization["id"] for organization in page["organizations"]])
    organizations = [
        OrganizationQm(
            id=organization["id"],
            name=organization["name"],
            description=organization["description"],
            role=organization["role"],
            member_count=organization["member_count"],
            created_at=organization["created_at"],
            # An organization without images has no entry, so it shows an empty list.
            images=[shown_image(image, file_links) for image in stored.get(organization["id"], [])],
        )
        for organization in page["organizations"]
    ]
    return ListMyOrganizationsQm(
        organizations=organizations, total=page["total"], limit=page["limit"], offset=page["offset"]
    )


def shown_image(image: StoredOrganizationImageQm, file_links: FileLinks) -> OrganizationImageQm:
    # Public since docs/plans/18-public-profiles.md, Step 6: the public profile shows its images
    # the same way.
    # Every stored fact but the key, which becomes the link anyone may open the image at.
    return OrganizationImageQm(
        id=image["id"],
        url=file_links.public_url(StorageKey(image["storage_key"])),
        filename=image["filename"],
        content_type=image["content_type"],
        size_bytes=image["size_bytes"],
        sha256=image["sha256"],
        width=image["width"],
        height=image["height"],
        position=image["position"],
        created_at=image["created_at"],
    )
