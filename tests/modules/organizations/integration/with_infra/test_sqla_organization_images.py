import hashlib
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.description import Description
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.modules.organizations.core.common.entities.organization import Organization, OrganizationId
from app.modules.organizations.core.common.entities.organization_image import (
    OrganizationImage,
    OrganizationImageId,
)
from app.modules.organizations.core.common.factories.organization_id_factory import create_organization_id
from app.modules.organizations.core.common.value_objects.organization_name import OrganizationName
from app.modules.organizations.outbound.adapters.sqla_organization_repository import SqlaOrganizationRepository
from app.modules.organizations.outbound.persistence_sqla.mappings.organization import organizations_table
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_image import (
    organization_images_table,
)
from tests.base.integration.with_infra.factories import create_user

# An organization's `images` field in the real Postgres tables (docs/plans/12-file-storage.md,
# Step 8; Decision 26): stored as the rows of organization_images, each with its place in the list
# as its position, and loaded with the organization. Each test reads the organization back from the
# database, not from the session's memory.

_UPLOADED_AT = datetime(2026, 12, 25, 11, 0, tzinfo=UTC)
_MAX = 10


async def _persist_organization(it_session: AsyncSession, it_user_service: UserService) -> OrganizationId:
    user = create_user(it_user_service)
    it_session.add(user)
    await it_session.commit()
    organization = Organization(
        id_=create_organization_id(),
        name=OrganizationName("Avengers"),
        description=Description("Earth's mightiest heroes."),
        created_by_user_id=UserId(user.id_),
        created_at=UtcDatetime(_UPLOADED_AT),
    )
    it_session.add(organization)
    await it_session.commit()
    return organization.id_


def _image(organization_id: OrganizationId, color: str) -> OrganizationImage:
    content = f"the {color} image".encode()
    return OrganizationImage(
        id_=OrganizationImageId(uuid4()),
        stored_file=StoredFile(
            storage_key=StorageKey.new(StorageVisibility.PUBLIC, f"organizations/{organization_id}/images", ".png"),
            filename=StoredFileName(f"{color}.png"),
            content_type="image/png",
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            width=512,
            height=512,
        ),
        created_at=UtcDatetime(_UPLOADED_AT),
    )


async def _load(it_session: AsyncSession, organization_id: OrganizationId) -> Organization:
    # A fresh read: nothing kept in the session's memory answers for the database.
    it_session.expunge_all()
    organization = await SqlaOrganizationRepository(it_session).get_by_id(organization_id, for_update=True)
    assert organization is not None
    return organization


async def _positions(it_session: AsyncSession, organization_id: OrganizationId) -> list[tuple[str, int]]:
    # Each row's file name and position, in position order: what the database itself holds.
    stmt = (
        select(organization_images_table.c.filename, organization_images_table.c.position)
        .where(organization_images_table.c.organization_id == organization_id)
        .order_by(organization_images_table.c.position)
    )
    return [(row.filename, row.position) for row in await it_session.execute(stmt)]


async def _with_blue_green_yellow(it_session: AsyncSession, it_user_service: UserService) -> OrganizationId:
    organization_id = await _persist_organization(it_session, it_user_service)
    organization = await _load(it_session, organization_id)
    for color in ("blue", "green", "yellow"):
        organization.add_image(_image(organization_id, color), max_images=_MAX)
    await it_session.commit()
    return organization_id


@pytest.mark.story("FIL.D2.OM.J1.A1")
async def test_images_added_come_back_with_the_organization_in_order(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    organization_id = await _persist_organization(it_session, it_user_service)
    organization = await _load(it_session, organization_id)
    blue = _image(organization_id, "blue")
    organization.add_image(blue, max_images=_MAX)
    organization.add_image(_image(organization_id, "green"), max_images=_MAX)
    await it_session.commit()

    reloaded = await _load(it_session, organization_id)

    assert [image.stored_file.filename.value for image in reloaded.images] == ["blue.png", "green.png"]
    assert reloaded.images[0].stored_file == blue.stored_file
    assert reloaded.images[0].created_at == blue.created_at
    assert await _positions(it_session, organization_id) == [("blue.png", 0), ("green.png", 1)]


@pytest.mark.story("FIL.D2.OM.J1.A2")
async def test_an_organization_without_images_comes_back_with_an_empty_list(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    organization_id = await _persist_organization(it_session, it_user_service)

    assert (await _load(it_session, organization_id)).images == []


@pytest.mark.story("FIL.D2.OM.J1.A3")
async def test_a_new_order_is_stored_as_the_rows_positions(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    organization_id = await _with_blue_green_yellow(it_session, it_user_service)
    organization = await _load(it_session, organization_id)
    blue, green, yellow = organization.images

    organization.reorder_images([yellow.id_, blue.id_, green.id_])
    await it_session.commit()

    assert await _positions(it_session, organization_id) == [("yellow.png", 0), ("blue.png", 1), ("green.png", 2)]
    reloaded = await _load(it_session, organization_id)
    assert [image.id_ for image in reloaded.images] == [yellow.id_, blue.id_, green.id_]


@pytest.mark.story("FIL.D2.OM.J1.A4")
async def test_deleting_the_logo_removes_its_row_and_the_others_move_up(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # position runs 0, 1, 2… with no gaps (the plan's "fields each file has"), so the next image is
    # the logo at position 0.
    organization_id = await _with_blue_green_yellow(it_session, it_user_service)
    organization = await _load(it_session, organization_id)

    organization.remove_image(organization.images[0].id_)
    await it_session.commit()

    assert await _positions(it_session, organization_id) == [("green.png", 0), ("yellow.png", 1)]


@pytest.mark.story("FIL.D6.SY.J1.A2")
async def test_a_deleted_organizations_images_go_with_it(
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # The rows leave with their owner by ON DELETE CASCADE (Decision 18); the files themselves are
    # deleted by Step 10's handler.
    organization_id = await _with_blue_green_yellow(it_session, it_user_service)
    it_session.expunge_all()

    await it_session.execute(delete(organizations_table).where(organizations_table.c.id == organization_id))
    await it_session.commit()

    assert await _positions(it_session, organization_id) == []
