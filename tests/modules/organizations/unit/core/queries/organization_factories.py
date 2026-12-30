from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.ports.file_links import FileLinks
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.queries.query_support.offset_pagination import OffsetPaginationParams
from app.base.core.queries.query_support.sorting import SortingParams
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.queries.ports.organization_reader import (
    ListMyInvitationsQm,
    ListMyOrganizationsQm,
    ListOrganizationMembersQm,
    OrganizationImageQm,
    OrganizationQm,
    OrganizationReader,
    StoredOrganizationImageQm,
)

# Shared fake for the organization query tests (ListMyOrganizations,
# ListOrganizationMembers, ListMyInvitations), like FakeApiKeyReader is for
# the API key queries.

type ReaderCall[T] = tuple[T, OffsetPaginationParams, SortingParams]


class FakeOrganizationReader(OrganizationReader):
    """Returns fixed results whatever is asked, and records every call's
    arguments, so a test can prove WHOSE data was asked for and that the
    pagination/sorting reached the reader unchanged."""

    def __init__(
        self,
        *,
        organizations: ListMyOrganizationsQm | None = None,
        members: ListOrganizationMembersQm | None = None,
        invitations: ListMyInvitationsQm | None = None,
        images: dict[UUID, list[StoredOrganizationImageQm]] | None = None,
    ) -> None:
        self._organizations = organizations or ListMyOrganizationsQm(organizations=[], total=0, limit=0, offset=0)
        self._members = members or ListOrganizationMembersQm(members=[], member_count=0, total=0, limit=0, offset=0)
        self._invitations = invitations or ListMyInvitationsQm(invitations=[], total=0, limit=0, offset=0)
        self._images = images or {}
        self.list_for_user_calls: list[ReaderCall[UserId]] = []
        self.list_members_calls: list[ReaderCall[OrganizationId]] = []
        self.list_invitations_for_user_calls: list[ReaderCall[UserId]] = []
        self.images_for_calls: list[list[UUID]] = []

    async def list_for_user(
        self,
        user_id: UserId,
        *,
        pagination: OffsetPaginationParams,
        sorting: SortingParams,
    ) -> ListMyOrganizationsQm:
        self.list_for_user_calls.append((user_id, pagination, sorting))
        return self._organizations

    async def list_members(
        self,
        organization_id: OrganizationId,
        *,
        pagination: OffsetPaginationParams,
        sorting: SortingParams,
    ) -> ListOrganizationMembersQm:
        self.list_members_calls.append((organization_id, pagination, sorting))
        return self._members

    async def list_invitations_for_user(
        self,
        user_id: UserId,
        *,
        pagination: OffsetPaginationParams,
        sorting: SortingParams,
    ) -> ListMyInvitationsQm:
        self.list_invitations_for_user_calls.append((user_id, pagination, sorting))
        return self._invitations

    async def images_for(self, organization_ids: Sequence[UUID]) -> dict[UUID, list[StoredOrganizationImageQm]]:
        # Like the real reader: only the organizations asked for, and none for one without images.
        self.images_for_calls.append(list(organization_ids))
        return {id_: self._images[id_] for id_ in organization_ids if id_ in self._images}


# An organization's images in the list and search answers (docs/plans/12-file-storage.md,
# Decision 38): the readers find the organizations, then the use case asks images_for and turns
# each storage key into a link.

_CREATED_AT = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)


class FakeFileLinks(FileLinks):
    """Answers as the disk adapter does (Decision 15): the app's own files route, then the key."""

    def public_url(self, key: StorageKey) -> str:
        return f"/files/{key.value}"


def found_organization(organization_id: UUID, name: str) -> OrganizationQm:
    """An organization as a reader or search adapter finds it: its images not read yet."""
    return OrganizationQm(
        id=organization_id,
        name=name,
        description=f"The {name}.",
        role=OrganizationRole.MEMBER,
        member_count=3,
        created_at=_CREATED_AT,
        images=[],
    )


def stored_image(organization_id: UUID, color: str, position: int) -> StoredOrganizationImageQm:
    """One image as images_for reads it, its storage key included."""
    return StoredOrganizationImageQm(
        id=UUID(int=position + 1),
        storage_key=f"public/organizations/{organization_id}/images/{color}.png",
        filename=f"{color}.png",
        content_type="image/png",
        size_bytes=100,
        sha256="a" * 64,
        width=512,
        height=256,
        position=position,
        created_at=_CREATED_AT,
    )


def shown_image(stored: StoredOrganizationImageQm) -> OrganizationImageQm:
    """The same image as an answer shows it: its link in place of its storage key (Decision 9)."""
    return OrganizationImageQm(
        id=stored["id"],
        url=f"/files/{stored['storage_key']}",
        filename=stored["filename"],
        content_type=stored["content_type"],
        size_bytes=stored["size_bytes"],
        sha256=stored["sha256"],
        width=stored["width"],
        height=stored["height"],
        position=stored["position"],
        created_at=stored["created_at"],
    )
