"""
An organization's images through the real app (docs/plans/12-file-storage.md, Step 8; Decision 26):

    POST   /api/v1/organizations/{organization_id}/images/              UploadOrganizationImage   (Admin)
    PUT    /api/v1/organizations/{organization_id}/images/order/        ReorderOrganizationImages (Admin)
    DELETE /api/v1/organizations/{organization_id}/images/{image_id}/   DeleteOrganizationImage   (Admin)

The images are made by Pillow inside each test and checked by the real PillowFileInspector; files go
to the test's own temporary folder (it_storage_settings), whose root is tmp_path.
"""

import hashlib
import io
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.outbound.persistence_sqla.mappings.organization_image import (
    organization_images_table,
)
from tests.base.integration.with_infra.csrf import CSRF_HEADER
from tests.modules.organizations.integration.with_infra.constants import ORGANIZATIONS_ENDPOINT
from tests.modules.organizations.integration.with_infra.helpers import (
    Account,
    add_membership,
    create_organization_as,
    log_in,
    new_account,
)
from tests.modules.organizations.integration.with_infra.search_index import make_organizations_searchable

# Organizations' default ORGANIZATION_IMAGES_MAX (Decision 5).
_IMAGES_MAX = 10


def _images_url(organization_id: UUID) -> str:
    return f"{ORGANIZATIONS_ENDPOINT}{organization_id}/images/"


def _png(color: str) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(buffer, format="PNG")
    return buffer.getvalue()


def _stored_files(root: Path) -> list[Path]:
    # Every file under the storage folder. A plain function: async tests may not touch the disk.
    return [path for path in root.rglob("*") if path.is_file()]


async def _upload(it_client: httpx2.AsyncClient, organization_id: UUID, color: str) -> httpx2.Response:
    # One multipart field, "file". The claimed type is ignored: the app checks the bytes.
    return await it_client.post(
        _images_url(organization_id), files={"file": (f"{color}.png", _png(color), "text/plain")}
    )


async def _positions(it_session: AsyncSession, organization_id: UUID) -> list[tuple[str, int]]:
    # What the database holds: each row's file name and position, in position order.
    it_session.expire_all()
    stmt = (
        select(organization_images_table.c.filename, organization_images_table.c.position)
        .where(organization_images_table.c.organization_id == organization_id)
        .order_by(organization_images_table.c.position)
    )
    return [(row.filename, row.position) for row in await it_session.execute(stmt)]


async def _avengers_with(
    it_client: httpx2.AsyncClient, owner: Account, colors: list[str]
) -> tuple[UUID, list[dict[str, Any]]]:
    # The owner creates the Avengers and uploads one image per color, in order. Leaves the owner
    # logged in.
    organization_id = await create_organization_as(it_client, owner)
    images = []
    for color in colors:
        r = await _upload(it_client, organization_id, color)
        assert r.status_code == 201, r.text
        images.append(r.json())
    return organization_id, images


@pytest.mark.story("FIL.D2.OM.J1.A1")
async def test_an_owner_adds_images_each_goes_last_and_its_link_serves_it(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)

    logo = await _upload(it_client, organization_id, "blue")
    green = await _upload(it_client, organization_id, "green")

    assert (logo.status_code, green.status_code) == (201, 201), green.text
    body = green.json()
    assert body["filename"] == "green.png"
    assert body["content_type"] == "image/png"
    assert body["sha256"] == hashlib.sha256(_png("green")).hexdigest()
    assert (body["width"], body["height"]) == (64, 64)
    # The logo stays first (Decision 4); the new image goes last.
    assert (logo.json()["position"], body["position"]) == (0, 1)
    assert body["url"].startswith(f"/files/public/organizations/{organization_id}/images/")
    assert "storage_key" not in body
    served = await it_client.get(body["url"])
    assert (served.status_code, served.content) == (200, _png("green"))


@pytest.mark.story("FIL.D2.OM.J1.A1")
async def test_one_image_over_the_limit_is_409_and_nothing_more_is_stored(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id, _ = await _avengers_with(it_client, owner, [f"#{n:06x}" for n in range(_IMAGES_MAX)])

    r = await _upload(it_client, organization_id, "white")

    assert r.status_code == 409, r.text
    assert len(_stored_files(tmp_path)) == _IMAGES_MAX


@pytest.mark.story("FIL.D2.OM.J1.A1")
@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_a_member_gets_403_and_an_outsider_404_and_neither_stores_anything(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    owner = await new_account(it_session, it_user_service)
    member = await new_account(it_session, it_user_service)
    outsider = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    await add_membership(it_session, organization_id, member, OrganizationRole.MEMBER)

    await log_in(it_client, member)
    as_member = await _upload(it_client, organization_id, "blue")
    await log_in(it_client, outsider)
    as_outsider = await _upload(it_client, organization_id, "blue")

    # 404 for the outsider, as for every organization route (ORG.D1.US.J2.A1).
    assert (as_member.status_code, as_outsider.status_code) == (403, 404)
    assert _stored_files(tmp_path) == []


@pytest.mark.story("FIL.D5.AT.J1.A3")
async def test_an_image_over_5_mib_is_413_and_nothing_is_stored(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    # One byte over STORAGE_IMAGE_MAX_BYTES: inside the route's body limit (the file plus the form's
    # room, Decision 36), so it reaches the upload, which refuses it before reading it as an image.
    owner = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)

    r = await it_client.post(
        _images_url(organization_id), files={"file": ("huge.png", b"x" * (5 * 1024 * 1024 + 1), "image/png")}
    )

    assert r.status_code == 413, r.text
    assert _stored_files(tmp_path) == []


@pytest.mark.story("FIL.D2.OM.J1.A3")
async def test_an_owner_puts_the_images_in_a_new_order_and_the_first_is_the_logo(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id, (blue, green, yellow) = await _avengers_with(it_client, owner, ["blue", "green", "yellow"])

    r = await it_client.put(
        f"{_images_url(organization_id)}order/", json={"image_ids": [yellow["id"], blue["id"], green["id"]]}
    )

    assert r.status_code == 200, r.text
    assert [(image["id"], image["position"]) for image in r.json()["images"]] == [
        (yellow["id"], 0),
        (blue["id"], 1),
        (green["id"], 2),
    ]
    assert await _positions(it_session, organization_id) == [("yellow.png", 0), ("blue.png", 1), ("green.png", 2)]


@pytest.mark.story("FIL.D2.OM.J1.A3")
async def test_an_order_that_leaves_an_image_out_is_400_and_the_order_is_kept(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id, (blue, green, _) = await _avengers_with(it_client, owner, ["blue", "green", "yellow"])

    r = await it_client.put(f"{_images_url(organization_id)}order/", json={"image_ids": [green["id"], blue["id"]]})

    assert r.status_code == 400, r.text
    assert await _positions(it_session, organization_id) == [("blue.png", 0), ("green.png", 1), ("yellow.png", 2)]


@pytest.mark.story("FIL.D2.OM.J1.A4")
async def test_deleting_the_logo_is_204_its_file_goes_and_the_next_image_is_the_logo(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id, (blue, _, _) = await _avengers_with(it_client, owner, ["blue", "green", "yellow"])

    r = await it_client.delete(f"{_images_url(organization_id)}{blue['id']}/")

    assert r.status_code == 204, r.text
    assert await _positions(it_session, organization_id) == [("green.png", 0), ("yellow.png", 1)]
    assert len(_stored_files(tmp_path)) == 2
    assert (await it_client.get(blue["url"])).status_code == 404


@pytest.mark.story("FIL.D5.AT.J2.A1")
async def test_another_organizations_image_is_404_and_stays(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    # Decision 1's cross-organization test: the owner of both asks for an X-Men image under the
    # Avengers. Only the Avengers' own list is searched, so it looks as if it doesn't exist.
    owner = await new_account(it_session, it_user_service)
    x_men_id, (x_men_logo,) = await _avengers_with(it_client, owner, ["red"])
    avengers_id = await create_organization_as(it_client, owner)

    r = await it_client.delete(f"{_images_url(avengers_id)}{x_men_logo['id']}/")

    assert r.status_code == 404, r.text
    assert await _positions(it_session, x_men_id) == [("red.png", 0)]
    assert len(_stored_files(tmp_path)) == 1


async def _issue_key(it_public_client: httpx2.AsyncClient, account: Account) -> str:
    # A small copy of test_organization_reads.py's helper: a real key through the public route,
    # whose raw value is shown only once.
    r = await it_public_client.post(
        "/v1/api-keys/",
        json={"identifier": account.username, "password": account.password, "expires_in_days": 30, "label": None},
    )
    assert r.status_code == 201, r.text
    return str(r.json()["raw_key"])


@pytest.mark.story("FIL.D2.OM.J1.A2")
async def test_a_member_sees_the_images_in_order_in_the_list_search_and_the_public_list(
    it_client: httpx2.AsyncClient,
    it_public_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    # Decisions 26 and 38: every answer that returns the organization carries its images, the first
    # being the logo, whichever route a member reads it through.
    owner = await new_account(it_session, it_user_service)
    member = await new_account(it_session, it_user_service)
    organization_id, (blue, green) = await _avengers_with(it_client, owner, ["blue", "green"])
    await add_membership(it_session, organization_id, member, OrganizationRole.MEMBER)
    await make_organizations_searchable(it_session)

    await log_in(it_client, member)
    listed = await it_client.get(ORGANIZATIONS_ENDPOINT)
    found = await it_client.get(f"{ORGANIZATIONS_ENDPOINT}search/", params={"q": "ave"})
    raw_key = await _issue_key(it_public_client, member)
    public = await it_public_client.get("/v1/organizations/", headers={"X-API-Key": raw_key})

    assert (listed.status_code, found.status_code, public.status_code) == (200, 200, 200)
    (organization,) = listed.json()["organizations"]
    # Each image whole, exactly as its upload answered it.
    assert organization["images"] == [blue, green]
    assert found.json()["organizations"] == [organization]
    assert public.json() == listed.json()


@pytest.mark.story("FIL.D5.AT.J2.A2")
async def test_an_upload_without_the_csrf_token_is_403(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    tmp_path: Path,
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)
    del it_client.headers[CSRF_HEADER]

    r = await _upload(it_client, organization_id, "blue")

    assert r.status_code == 403, r.text
    assert _stored_files(tmp_path) == []
