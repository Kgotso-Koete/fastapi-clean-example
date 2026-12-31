from uuid import uuid4

import pytest

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.modules.organizations.core.commands.reorder_organization_images import (
    ReorderOrganizationImages,
    ReorderOrganizationImagesRequest,
)
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization_image import OrganizationImageId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.core.common.organization_exceptions import ImageOrderError
from tests.base.unit.core.commands.api_keys.factories import FakeTransactionManager
from tests.base.unit.core.commands.user_documents.factories import FakeFileStorage
from tests.base.unit.core.common.services.factories import create_user
from tests.modules.organizations.unit.core.commands.factories import create_current_organization_service
from tests.modules.organizations.unit.core.commands.organization_images.factories import (
    FakeImagesOrganizationRepository,
    make_image,
    make_organization,
)

# Putting an organization's images in a new order (docs/plans/12-file-storage.md, Step 8;
# Decisions 4 and 26): an Admin or Owner sends every image's id once, and the first becomes the logo.
pytestmark = pytest.mark.story("FIL.D2.OM.J1.A3")


class _Harness:
    """The Avengers with three images, blue (the logo), green and yellow, and a caller in it."""

    def __init__(self, *, caller_role: OrganizationRole | None = OrganizationRole.ADMIN) -> None:
        caller = create_user()
        self.organization = make_organization(caller.id_)
        self.blue, self.green, self.yellow = (
            make_image(self.organization, OrganizationImageId(uuid4())) for _ in range(3)
        )
        for image in (self.blue, self.green, self.yellow):
            self.organization.add_image(image, max_images=10)
        self.repository = FakeImagesOrganizationRepository(self.organization)
        self.transaction_manager = FakeTransactionManager()
        self.sut = ReorderOrganizationImages(
            current_organization_service=create_current_organization_service(caller, caller_role),
            organization_repository=self.repository,
            file_storage=FakeFileStorage(),
            transaction_manager=self.transaction_manager,
        )

    def request(self, image_ids: list[OrganizationImageId]) -> ReorderOrganizationImagesRequest:
        return ReorderOrganizationImagesRequest(organization_id=self.organization.id_, image_ids=list(image_ids))

    def assert_order_unchanged(self) -> None:
        assert self.organization.images == [self.blue, self.green, self.yellow]
        assert self.transaction_manager.commit_call_count == 0


async def test_the_images_take_the_new_order_and_the_answer_is_the_whole_list() -> None:
    h = _Harness()

    response = await h.sut.execute(h.request([h.yellow.id_, h.blue.id_, h.green.id_]))

    assert h.organization.images == [h.yellow, h.blue, h.green]
    assert h.transaction_manager.commit_call_count == 1
    # Each image's fields, its link and its new place: yellow is the logo now.
    assert [(image["id"], image["position"]) for image in response["images"]] == [
        (h.yellow.id_, 0),
        (h.blue.id_, 1),
        (h.green.id_, 2),
    ]
    assert response["images"][0]["url"] == f"/files/{h.yellow.stored_file.storage_key.value}"


async def test_the_organizations_row_is_locked_while_the_order_changes() -> None:
    h = _Harness()

    await h.sut.execute(h.request([h.green.id_, h.blue.id_, h.yellow.id_]))

    assert h.repository.for_update_calls == [True]


async def test_an_order_that_leaves_an_image_out_changes_nothing() -> None:
    h = _Harness()

    with pytest.raises(ImageOrderError):
        await h.sut.execute(h.request([h.green.id_, h.blue.id_]))

    h.assert_order_unchanged()


async def test_a_member_cant_reorder() -> None:
    h = _Harness(caller_role=OrganizationRole.MEMBER)

    with pytest.raises(AuthorizationError):
        await h.sut.execute(h.request([h.green.id_, h.blue.id_, h.yellow.id_]))

    h.assert_order_unchanged()


async def test_an_outsider_is_told_the_organization_does_not_exist() -> None:
    h = _Harness(caller_role=None)

    with pytest.raises(OrganizationNotFoundError):
        await h.sut.execute(h.request([h.green.id_, h.blue.id_, h.yellow.id_]))

    h.assert_order_unchanged()
