import hashlib
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Final
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.storage_key import StorageKey, StorageVisibility
from app.base.core.common.value_objects.stored_file import StoredFile
from app.base.core.common.value_objects.stored_file_name import StoredFileName
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.modules.organizations.core.common.entities.organization import OrganizationId
from app.modules.organizations.core.common.entities.organization_image import OrganizationImage, OrganizationImageId
from app.modules.organizations.core.common.entities.organization_membership import OrganizationRole
from app.modules.organizations.outbound.adapters.sqla_organization_repository import SqlaOrganizationRepository
from tests.modules.organizations.integration.with_infra.constants import ORGANIZATIONS_ENDPOINT
from tests.modules.organizations.integration.with_infra.helpers import (
    Account,
    add_membership,
    create_organization_as,
    log_in,
    new_account,
)

# GetPublicOrganizationProfile end to end (docs/plans/18-public-profiles.md, Step 7):
# GET /api/v1/public-profiles/organizations/{organization_id}/, through the real HTTP stack, DI
# container and Postgres, with no session cookie, API key or CSRF token.
pytestmark = pytest.mark.story("PUB.D1.VI.J1.A1")

PUBLIC_ORGANIZATION_PROFILES_ENDPOINT: Final[str] = "/api/v1/public-profiles/organizations/"

# create_organization_as() always creates "Avengers", described as "Earth's mightiest heroes.".
_NAME = "Avengers"
_DESCRIPTION = "Earth's mightiest heroes."


def _profile_url(organization_id: UUID | str) -> str:
    return f"{PUBLIC_ORGANIZATION_PROFILES_ENDPOINT}{organization_id}/"


async def _set_visibility(it_client: httpx2.AsyncClient, organization_id: UUID, visibility: str) -> None:
    # Through the real route, as the organization's Owner or Admin (Step 4), who is logged in.
    r = await it_client.put(f"{ORGANIZATIONS_ENDPOINT}{organization_id}/visibility/", json={"visibility": visibility})
    assert r.status_code == 200, r.text


@pytest.fixture
async def visitor(it_client: httpx2.AsyncClient, it_fastapi_app: FastAPI) -> AsyncIterator[httpx2.AsyncClient]:
    # Someone else's browser: a second client on the same app (it_client has started its lifespan),
    # with no cookie, no CSRF token and no API key, which has never logged in.
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=it_fastapi_app),
        base_url="http://test",
    ) as client:
        yield client


async def _public_organization(it_client: httpx2.AsyncClient, owner: Account) -> UUID:
    organization_id = await create_organization_as(it_client, owner)
    await _set_visibility(it_client, organization_id, "public")
    return organization_id


async def _add_images(it_session: AsyncSession, organization_id: UUID, *colors: str) -> list[OrganizationImage]:
    # Straight into the organization's `images` field, the only way in, as the upload use case does;
    # no file is stored, since a profile shows only each image's link.
    it_session.expunge_all()
    organization = await SqlaOrganizationRepository(it_session).get_by_id(
        OrganizationId(organization_id), for_update=True
    )
    assert organization is not None
    images = []
    for color in colors:
        content = f"the {color} image".encode()
        image = OrganizationImage(
            id_=OrganizationImageId(uuid4()),
            stored_file=StoredFile(
                storage_key=StorageKey.new(StorageVisibility.PUBLIC, f"organizations/{organization_id}/images", ".png"),
                filename=StoredFileName(f"{color}.png"),
                content_type="image/png",
                size_bytes=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
                width=512,
                height=256,
            ),
            created_at=UtcDatetime(datetime(2026, 12, 31, 9, 0, tzinfo=UTC)),
        )
        organization.add_image(image, max_images=10)
        images.append(image)
    await it_session.commit()
    return images


@pytest.mark.story("PUB.D3.AT.J1.A2")
async def test_a_visitor_sees_exactly_the_four_fields_with_the_logo_first(
    it_client: httpx2.AsyncClient,
    visitor: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id = await _public_organization(it_client, owner)
    logo, tower = await _add_images(it_session, organization_id, "blue", "green")

    r = await visitor.get(_profile_url(organization_id))

    assert r.status_code == 200, r.text
    profile = r.json()
    # The whole set of field names, so one added later fails here until it's chosen on purpose
    # (Decision 7): never the members, member count, roles, documents, creator or dates.
    assert set(profile) == {"id", "name", "description", "images"}
    assert profile["id"] == str(organization_id)
    assert profile["name"] == _NAME
    assert profile["description"] == _DESCRIPTION
    assert [image["id"] for image in profile["images"]] == [str(logo.id_), str(tower.id_)]
    assert [image["position"] for image in profile["images"]] == [0, 1]
    # Each image with its link, never its storage key (plan 12, Decision 9).
    assert set(profile["images"][0]) == {
        "id",
        "url",
        "filename",
        "content_type",
        "size_bytes",
        "sha256",
        "width",
        "height",
        "position",
        "created_at",
    }
    assert profile["images"][0]["url"].endswith(logo.stored_file.storage_key.value)


async def test_a_logged_in_member_gets_the_same_answer_as_a_visitor(
    it_client: httpx2.AsyncClient,
    visitor: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    member = await new_account(it_session, it_user_service)
    organization_id = await _public_organization(it_client, owner)
    await add_membership(it_session, organization_id, member, OrganizationRole.MEMBER)
    await log_in(it_client, member)

    as_member = await it_client.get(_profile_url(organization_id))
    as_visitor = await visitor.get(_profile_url(organization_id))

    assert as_member.status_code == 200, as_member.text
    assert as_member.json() == as_visitor.json()


@pytest.mark.story("PUB.D3.AT.J1.A1")
async def test_a_private_organization_and_a_missing_one_get_the_same_404_byte_for_byte(
    it_client: httpx2.AsyncClient,
    visitor: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    private_id = await create_organization_as(it_client, owner)

    private = await visitor.get(_profile_url(private_id))
    missing = await visitor.get(_profile_url(uuid4()))

    assert private.status_code == 404, private.text
    assert missing.status_code == 404, missing.text
    assert private.content == missing.content
    # The use case's own message: a missing route's generic 404 can't produce it.
    assert "Profile not found." in private.text


@pytest.mark.story("PUB.D3.AT.J1.A1")
async def test_an_id_that_is_not_a_uuid_is_422(visitor: httpx2.AsyncClient) -> None:
    # Refused by its shape, whatever exists, so it tells nobody anything.
    r = await visitor.get(_profile_url("avengers"))

    assert r.status_code == 422, r.text


@pytest.mark.story("PUB.D1.OM.J1.A1")
@pytest.mark.story("PUB.D1.OM.J1.A2")
async def test_journey_make_public_a_visitor_reads_it_make_private_the_visitor_gets_404(
    it_client: httpx2.AsyncClient,
    visitor: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    owner = await new_account(it_session, it_user_service)
    organization_id = await create_organization_as(it_client, owner)

    # Private from the start: the visitor finds nothing.
    before = await visitor.get(_profile_url(organization_id))
    assert before.status_code == 404, before.text

    # The Owner, still logged in, makes it public: the visitor reads it.
    await _set_visibility(it_client, organization_id, "public")
    shown = await visitor.get(_profile_url(organization_id))
    assert shown.status_code == 200, shown.text
    assert shown.json()["name"] == _NAME

    # The Owner makes it private again: from that moment the visitor gets 404 (PUB.D1.OM.J1.A2).
    await _set_visibility(it_client, organization_id, "private")
    after = await visitor.get(_profile_url(organization_id))
    assert after.status_code == 404, after.text
