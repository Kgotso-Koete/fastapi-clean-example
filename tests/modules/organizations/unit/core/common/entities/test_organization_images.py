"""
An organization's `images` field (docs/plans/12-file-storage.md, Step 8; Decisions 4, 5 and 26): an
ordered list of OrganizationImage, the first being the logo, changed only through the
organization's own methods. The limit is a setting (STORAGE_ORGANIZATION_IMAGES_MAX), so it reaches
add_image as a plain value, the way the upload use cases receive theirs.
"""

import hashlib
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.file_exceptions import FileCountLimitError
from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.storage_key import StorageKey
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.modules.organizations.core.common.entities.organization import Organization, OrganizationId
from app.modules.organizations.core.common.entities.organization_image import (
    OrganizationImage,
    OrganizationImageId,
)
from app.modules.organizations.core.common.organization_exceptions import (
    ImageOrderError,
    OrganizationImageNotFoundError,
)
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName

_NOW = UtcDatetime(datetime(2026, 12, 25, 10, 0, tzinfo=UTC))
# Decision 5's default for STORAGE_ORGANIZATION_IMAGES_MAX.
_MAX = 10


def _organization() -> Organization:
    # Built exactly as every existing caller builds an Organization, with no images argument.
    return Organization(
        id_=OrganizationId(uuid4()),
        name=OrganizationName("Avengers"),
        description=Description("Earth's mightiest heroes."),
        created_by_user_id=UserId(uuid4()),
        created_at=_NOW,
    )


def _image(organization: Organization) -> OrganizationImage:
    content = b"a PNG's bytes"
    return OrganizationImage(
        id_=OrganizationImageId(uuid4()),
        stored_file=StoredFile(
            storage_key=StorageKey(f"public/organizations/{organization.id_}/images/Ub7Hn2qWc5LxDe0sGt4kRz8m.png"),
            filename=StoredFileName("logo.png"),
            content_type="image/png",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            width=512,
            height=512,
        ),
        created_at=_NOW,
    )


def _with_images(count: int) -> tuple[Organization, list[OrganizationImage]]:
    sut = _organization()
    images = [_image(sut) for _ in range(count)]
    for image in images:
        sut.add_image(image, max_images=_MAX)
    return sut, images


@pytest.mark.story("FIL.D2.OM.J1.A2")
def test_an_organization_built_without_images_has_an_empty_list() -> None:
    # The argument's empty default keeps every existing caller working unchanged.
    assert _organization().images == []


@pytest.mark.story("FIL.D2.OM.J1.A1")
def test_a_new_image_goes_last() -> None:
    sut, (blue, green) = _with_images(2)
    yellow = _image(sut)

    sut.add_image(yellow, max_images=_MAX)

    assert sut.images == [blue, green, yellow]


@pytest.mark.story("FIL.D2.OM.J1.A1")
def test_one_image_over_the_limit_is_refused_and_the_list_is_kept() -> None:
    # Checked by the organization itself (Decision 26), with the configured limit.
    sut, images = _with_images(_MAX)

    with pytest.raises(FileCountLimitError):
        sut.add_image(_image(sut), max_images=_MAX)

    assert sut.images == images


@pytest.mark.story("FIL.D2.OM.J1.A4")
def test_deleting_the_logo_makes_the_next_image_the_logo() -> None:
    # Returned, so the use case can delete its file once the change is committed (Decision 17).
    # The first image is the logo (Decision 4), so the ones after it move up.
    sut, (blue, green, yellow) = _with_images(3)

    removed = sut.remove_image(blue.id_)

    assert removed is blue
    assert sut.images == [green, yellow]


@pytest.mark.story("FIL.D2.OM.J1.A4")
def test_deleting_an_image_the_organization_doesnt_have_is_not_found() -> None:
    sut, images = _with_images(2)

    with pytest.raises(OrganizationImageNotFoundError):
        sut.remove_image(OrganizationImageId(uuid4()))

    assert sut.images == images


@pytest.mark.story("FIL.D2.OM.J1.A3")
def test_reordering_puts_the_images_in_the_order_given() -> None:
    # The first id given becomes the logo (Decision 4).
    sut, (blue, green, yellow) = _with_images(3)

    sut.reorder_images([yellow.id_, blue.id_, green.id_])

    assert sut.images == [yellow, blue, green]


@pytest.mark.story("FIL.D2.OM.J1.A3")
@pytest.mark.parametrize(
    "case",
    ["one left out", "one repeated", "one from elsewhere"],
)
def test_an_order_that_doesnt_name_every_image_exactly_once_is_refused_and_the_order_kept(case: str) -> None:
    sut, (blue, green, yellow) = _with_images(3)
    orders = {
        "one left out": [green.id_, blue.id_],
        "one repeated": [green.id_, blue.id_, blue.id_],
        "one from elsewhere": [green.id_, blue.id_, OrganizationImageId(uuid4())],
    }

    with pytest.raises(ImageOrderError):
        sut.reorder_images(orders[case])

    assert sut.images == [blue, green, yellow]
