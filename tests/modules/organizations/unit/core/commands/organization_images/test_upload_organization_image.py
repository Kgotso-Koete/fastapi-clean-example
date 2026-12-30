import hashlib
from uuid import uuid4

import pytest

from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.file_exceptions import FileCountLimitError, FileTooLargeError
from app.base.core.common.ports.file_inspector import FileRefusedError, InspectedFile
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.modules.organizations.core.commands.upload_organization_image import (
    UploadOrganizationImage,
    UploadOrganizationImageRequest,
)
from app.modules.organizations.core.common.authorization.organization_exceptions import OrganizationNotFoundError
from app.modules.organizations.core.common.entities.organization_image import OrganizationImageId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from tests.base.unit.core.commands.api_keys.factories import FakeUtcTimer
from tests.base.unit.core.commands.user_documents.factories import FakeFileInspector, FakeFileStorage
from tests.base.unit.core.common.services.factories import create_user
from tests.modules.organizations.unit.core.commands.factories import NOW, create_current_organization_service
from tests.modules.organizations.unit.core.commands.organization_images.factories import (
    FakeImagesOrganizationRepository,
    LoggingTransactionManager,
    make_image,
    make_organization,
)

# Adding an image to an organization's `images` field (docs/plans/12-file-storage.md, Step 8;
# Decisions 8, 13, 26 and 27): an Admin or Owner only; checked as an image by its content, kept byte
# for byte under a random public key in the organization's folder, and added last by the
# organization itself, which keeps the configured limit.
pytestmark = pytest.mark.story("FIL.D2.OM.J1.A1")

_PNG = InspectedFile(content_type="image/png", extension=".png", width=512, height=512)
_PNG_BYTES = b"a stand-in for the Avengers' green image"
_MAX_BYTES = 1024
_MAX_IMAGES = 3


class _Harness:
    """
    The Avengers, holding `existing` images, and a caller with `caller_role` in it (None: not a
    member). `organization_exists=False` is the row deleted after the role check passed.
    """

    def __init__(
        self,
        *,
        caller_role: OrganizationRole | None = OrganizationRole.ADMIN,
        existing: int = 0,
        organization_exists: bool = True,
        refuse: bool = False,
        fail_commit: bool = False,
    ) -> None:
        self.caller = create_user()
        self.organization = make_organization(self.caller.id_)
        for _ in range(existing):
            self.organization.add_image(
                make_image(self.organization, OrganizationImageId(uuid4())), max_images=_MAX_IMAGES
            )
        self.log: list[str] = []
        self.storage = FakeFileStorage(self.log)
        self.inspector = FakeFileInspector(_PNG, refuse=refuse)
        self.repository = FakeImagesOrganizationRepository(self.organization if organization_exists else None)
        self.transaction_manager = LoggingTransactionManager(self.log, fail=fail_commit)
        self.sut = UploadOrganizationImage(
            current_organization_service=create_current_organization_service(self.caller, caller_role),
            organization_repository=self.repository,
            file_storage=self.storage,
            file_inspector=self.inspector,
            transaction_manager=self.transaction_manager,
            utc_timer=FakeUtcTimer(UtcDatetime(NOW)),
            max_image_bytes=_MAX_BYTES,
            max_images=_MAX_IMAGES,
        )

    def request(self, content: bytes = _PNG_BYTES) -> UploadOrganizationImageRequest:
        return UploadOrganizationImageRequest(
            organization_id=self.organization.id_, filename="Avengers green.png", content=content
        )

    def assert_nothing_stored(self) -> None:
        assert self.storage.files == {}
        assert self.transaction_manager.commit_call_count == 0


@pytest.mark.parametrize("caller_role", [OrganizationRole.ADMIN, OrganizationRole.OWNER])
async def test_the_image_is_kept_byte_for_byte_under_a_public_key_and_goes_last(caller_role: OrganizationRole) -> None:
    h = _Harness(caller_role=caller_role, existing=1)
    [logo] = h.organization.images

    await h.sut.execute(h.request())

    # The logo stays first (Decision 4); the new image goes last.
    assert h.organization.images[0] is logo
    stored = h.organization.images[1].stored_file
    # Public, in the organization's own folder (Decisions 11, 12 and 27).
    assert stored.storage_key.value.startswith(f"public/organizations/{h.organization.id_}/images/")
    assert stored.storage_key.value.endswith(".png")
    # Byte for byte (Decision 8).
    assert h.storage.files == {stored.storage_key: _PNG_BYTES}
    assert stored.sha256 == hashlib.sha256(_PNG_BYTES).hexdigest()
    assert (stored.content_type, stored.width, stored.height) == ("image/png", 512, 512)
    assert h.log == ["save", "commit"]


async def test_the_answer_carries_the_images_fields_its_link_and_its_place() -> None:
    h = _Harness(existing=1)

    response = await h.sut.execute(h.request())

    image = h.organization.images[1]
    assert response == {
        "id": image.id_,
        # From the storage port (Decision 9); on disk, the app's own files route (Decision 15).
        "url": f"/files/{image.stored_file.storage_key.value}",
        "filename": "Avengers-green.png",
        "content_type": "image/png",
        "size_bytes": len(_PNG_BYTES),
        "sha256": hashlib.sha256(_PNG_BYTES).hexdigest(),
        "width": 512,
        "height": 512,
        "position": 1,
        "created_at": NOW,
    }


async def test_the_organizations_row_is_locked_so_two_uploads_cant_both_take_the_last_place() -> None:
    h = _Harness()

    await h.sut.execute(h.request())

    assert h.repository.for_update_calls == [True]


async def test_one_image_over_the_limit_is_refused_and_stores_nothing() -> None:
    # The organization refuses it (Decision 26) before any file is written.
    h = _Harness(existing=_MAX_IMAGES)

    with pytest.raises(FileCountLimitError):
        await h.sut.execute(h.request())

    h.assert_nothing_stored()
    assert len(h.organization.images) == _MAX_IMAGES


async def test_a_member_cant_add_an_image() -> None:
    h = _Harness(caller_role=OrganizationRole.MEMBER)

    with pytest.raises(AuthorizationError):
        await h.sut.execute(h.request())

    h.assert_nothing_stored()


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_an_outsider_is_told_the_organization_does_not_exist() -> None:
    # 404 rather than 403, as for every organization route (ORG.D1.US.J2.A1).
    h = _Harness(caller_role=None)

    with pytest.raises(OrganizationNotFoundError):
        await h.sut.execute(h.request())

    h.assert_nothing_stored()


async def test_an_organization_gone_after_the_role_check_is_not_found() -> None:
    h = _Harness(caller_role=OrganizationRole.OWNER, organization_exists=False)

    with pytest.raises(OrganizationNotFoundError):
        await h.sut.execute(h.request())

    h.assert_nothing_stored()


async def test_a_failed_commit_deletes_the_file_it_wrote() -> None:
    h = _Harness(fail_commit=True)

    with pytest.raises(RuntimeError, match="the database went away"):
        await h.sut.execute(h.request())

    assert h.log == ["save", "commit", "delete"]
    assert h.storage.files == {}


@pytest.mark.story("FIL.D5.AT.J1.A1")
async def test_a_file_that_isnt_an_allowed_image_stores_nothing() -> None:
    h = _Harness(refuse=True)

    with pytest.raises(FileRefusedError):
        await h.sut.execute(h.request(b"<svg onload=alert(1)>"))

    h.assert_nothing_stored()
    assert h.organization.images == []


@pytest.mark.story("FIL.D5.AT.J1.A3")
async def test_an_image_over_the_size_limit_is_refused_before_it_is_inspected() -> None:
    h = _Harness()

    with pytest.raises(FileTooLargeError):
        await h.sut.execute(h.request(b"x" * (_MAX_BYTES + 1)))

    h.assert_nothing_stored()
    assert h.inspector.inspected == []
