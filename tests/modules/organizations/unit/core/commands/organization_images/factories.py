import hashlib
from datetime import timedelta

from app.base.core.commands.ports.transaction_manager import TransactionManager
from app.base.core.common.entities.types_ import UserId
from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.modules.organizations.core.commands.ports.organization_repository import OrganizationRepository
from app.modules.organizations.core.common.entities.organization import Organization, OrganizationId
from app.modules.organizations.core.common.entities.organization_image import (
    OrganizationImage,
    OrganizationImageId,
)
from app.modules.organizations.core.common.entities.organization_membership import (
    OrganizationMembership,
    OrganizationMembershipId,
)
from app.modules.organizations.core.common.factories.organization_id_factory import create_organization_id
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName
from tests.modules.organizations.unit.core.commands.factories import NOW

# Shared fakes for the unit tests of an organization's images (docs/plans/12-file-storage.md,
# Step 8): uploading, reordering and deleting. The file storage and inspector fakes are base's
# (tests/base/unit/core/commands/user_documents/factories.py), since both apps share the ports.


def make_organization(creator: UserId) -> Organization:
    return Organization(
        id_=create_organization_id(),
        name=OrganizationName("Avengers"),
        description=Description("Earth's mightiest heroes."),
        created_by_user_id=creator,
        created_at=UtcDatetime(NOW - timedelta(days=30)),
    )


def make_image(organization: Organization, image_id: OrganizationImageId) -> OrganizationImage:
    """A stored PNG of the organization's, as UploadOrganizationImage would have recorded it."""
    content = f"the bytes of image {image_id}".encode()
    return OrganizationImage(
        id_=image_id,
        stored_file=StoredFile(
            storage_key=StorageKey.new(StorageVisibility.PUBLIC, f"organizations/{organization.id_}/images", ".png"),
            filename=StoredFileName("logo.png"),
            content_type="image/png",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            width=512,
            height=512,
        ),
        created_at=UtcDatetime(NOW - timedelta(days=1)),
    )


class FakeImagesOrganizationRepository(OrganizationRepository):
    """
    Holds one organization (or none, as if it was deleted after the role check), and records
    whether each load asked for the row's lock. Nothing else is used by the image use cases, so
    every other method raises NotImplementedError.
    """

    def __init__(self, organization: Organization | None) -> None:
        self._organization = organization
        self.for_update_calls: list[bool] = []

    def add(self, organization: Organization) -> None:
        raise NotImplementedError

    async def get_by_id(self, organization_id: OrganizationId, *, for_update: bool = False) -> Organization | None:
        self.for_update_calls.append(for_update)
        if self._organization is not None and self._organization.id_ == organization_id:
            return self._organization
        return None

    async def delete(self, organization: Organization) -> None:
        raise NotImplementedError

    def add_membership(self, membership: OrganizationMembership) -> None:
        raise NotImplementedError

    async def get_membership_by_id(
        self,
        organization_id: OrganizationId,
        membership_id: OrganizationMembershipId,
    ) -> OrganizationMembership | None:
        raise NotImplementedError

    async def get_membership_for_user(
        self,
        organization_id: OrganizationId,
        user_id: UserId,
    ) -> OrganizationMembership | None:
        raise NotImplementedError

    async def delete_membership(self, membership: OrganizationMembership) -> None:
        raise NotImplementedError

    async def count_owners(self, organization_id: OrganizationId) -> int:
        raise NotImplementedError


class LoggingTransactionManager(TransactionManager):
    """Writes "commit" into the same log the storage writes into, and can fail as a dead database."""

    def __init__(self, log: list[str], *, fail: bool = False) -> None:
        self._log = log
        self._fail = fail
        self.commit_call_count = 0

    async def commit(self) -> None:
        self._log.append("commit")
        self.commit_call_count += 1
        if self._fail:
            raise RuntimeError("the database went away")
