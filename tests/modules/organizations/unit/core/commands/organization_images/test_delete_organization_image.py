from uuid import uuid4

import pytest

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.modules.organizations.core.commands.delete_organization_image import (
    DeleteOrganizationImage,
    DeleteOrganizationImageRequest,
)
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization_image import OrganizationImageId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.common.organization_exceptions import OrganizationImageNotFoundError
from tests.base.unit.core.commands.user_documents.factories import FakeFileStorage
from tests.base.unit.core.common.services.factories import create_user
from tests.modules.organizations.unit.core.commands.factories import create_current_organization_service
from tests.modules.organizations.unit.core.commands.organization_images.factories import (
    FakeImagesOrganizationRepository,
    LoggingTransactionManager,
    make_image,
    make_organization,
)

# Deleting one of an organization's images (docs/plans/12-file-storage.md, Step 8; Decisions 17 and
# 26): an Admin or Owner only; the change is committed first, then the file deleted.
pytestmark = pytest.mark.story("FIL.D2.OM.J1.A4")


class _Harness:
    """The Avengers with two images, blue (the logo) and green, and a caller in it."""

    def __init__(self, *, caller_role: OrganizationRole | None = OrganizationRole.ADMIN) -> None:
        caller = create_user()
        self.organization = make_organization(caller.id_)
        self.blue, self.green = (make_image(self.organization, OrganizationImageId(uuid4())) for _ in range(2))
        for image in (self.blue, self.green):
            self.organization.add_image(image, max_images=10)
        self.log: list[str] = []
        self.storage = FakeFileStorage(self.log)
        self.repository = FakeImagesOrganizationRepository(self.organization)
        self.transaction_manager = LoggingTransactionManager(self.log)
        self.sut = DeleteOrganizationImage(
            current_organization_service=create_current_organization_service(caller, caller_role),
            organization_repository=self.repository,
            file_storage=self.storage,
            transaction_manager=self.transaction_manager,
        )

    def request(self, image_id: OrganizationImageId) -> DeleteOrganizationImageRequest:
        return DeleteOrganizationImageRequest(organization_id=self.organization.id_, image_id=image_id)

    def assert_nothing_changed(self) -> None:
        assert self.organization.images == [self.blue, self.green]
        assert self.log == []


async def test_deleting_the_logo_commits_then_deletes_its_file_and_the_next_image_is_the_logo() -> None:
    h = _Harness()

    await h.sut.execute(h.request(h.blue.id_))

    assert h.organization.images == [h.green]
    # The row first, then the file (Decision 17): a crash in between leaves only a harmless file.
    assert h.log == ["commit", "delete"]
    assert h.storage.deleted == [h.blue.stored_file.storage_key]
    assert h.repository.for_update_calls == [True]


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_an_image_the_organization_doesnt_have_is_not_found_and_nothing_is_deleted() -> None:
    # Another organization's image gets this too, since only this organization's list is searched.
    h = _Harness()

    with pytest.raises(OrganizationImageNotFoundError):
        await h.sut.execute(h.request(OrganizationImageId(uuid4())))

    h.assert_nothing_changed()


async def test_a_member_cant_delete_an_image() -> None:
    h = _Harness(caller_role=OrganizationRole.MEMBER)

    with pytest.raises(AuthorizationError):
        await h.sut.execute(h.request(h.blue.id_))

    h.assert_nothing_changed()


async def test_an_outsider_is_told_the_organization_does_not_exist() -> None:
    h = _Harness(caller_role=None)

    with pytest.raises(OrganizationNotFoundError):
        await h.sut.execute(h.request(h.blue.id_))

    h.assert_nothing_changed()
