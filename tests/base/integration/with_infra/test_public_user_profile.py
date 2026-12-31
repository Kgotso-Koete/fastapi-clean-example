from collections.abc import AsyncIterator
from typing import Final
from uuid import uuid4

import httpx2
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.visibility import Visibility
from app.base.outbound.adapters.sqla_user_profile_visibility_repository import SqlaUserProfileVisibilityRepository
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.factories import create_raw_password, create_user_with_password

# GetPublicUserProfile end to end (docs/plans/18-public-profiles.md, Step 13):
# GET /api/v1/public-profiles/users/{username}/, through the real HTTP stack, DI container and
# Postgres, with no session cookie, API key or CSRF token.
pytestmark = pytest.mark.story("PUB.D2.VI.J1.A1")

PUBLIC_USER_PROFILES_ENDPOINT: Final[str] = "/api/v1/public-profiles/users/"
PUBLIC_ORGANIZATION_PROFILES_ENDPOINT: Final[str] = "/api/v1/public-profiles/organizations/"
PROFILE_VISIBILITY_ENDPOINT: Final[str] = "/api/v1/account/profile/visibility/"


@pytest.fixture
async def visitor(it_client: httpx2.AsyncClient, it_fastapi_app: FastAPI) -> AsyncIterator[httpx2.AsyncClient]:
    # Someone else's browser: a second client on the same app (it_client has started its lifespan),
    # with no cookie, no CSRF token and no API key, which has never logged in.
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=it_fastapi_app),
        base_url="http://test",
    ) as client:
        yield client


async def _log_in_new_user(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> str:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    await authenticate(it_client, user.username.value, password)
    return user.username.value


async def _set_visibility(it_client: httpx2.AsyncClient, visibility: str) -> None:
    # Through the real route, as the logged-in person (Step 10).
    r = await it_client.put(PROFILE_VISIBILITY_ENDPOINT, json={"visibility": visibility})
    assert r.status_code == 200, r.text


@pytest.mark.story("PUB.D3.AT.J1.A2")
async def test_a_visitor_sees_exactly_the_username_description_and_images(
    it_client: httpx2.AsyncClient,
    visitor: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    username = await _log_in_new_user(it_client, it_session, it_user_service)
    await _set_visibility(it_client, "public")

    r = await visitor.get(f"{PUBLIC_USER_PROFILES_ENDPOINT}{username}/")

    assert r.status_code == 200, r.text
    # The whole answer: never the id, email address, phone number, role, whether active, or dates
    # (Decision 7). This account has no description and no picture.
    assert r.json() == {"username": username, "description": None, "images": []}


@pytest.mark.story("PUB.D3.AT.J1.A1")
async def test_private_deactivated_and_missing_get_the_same_404_as_an_organization_byte_for_byte(
    it_client: httpx2.AsyncClient,
    visitor: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    private = await _log_in_new_user(it_client, it_session, it_user_service)
    # An account that made its profile public and was then deactivated by an admin: its choice is
    # written straight into the table, since a deactivated account can't log in to make it.
    deactivated = await create_user_with_password(it_user_service, raw_password=create_raw_password())
    deactivated.is_active = False
    it_session.add(deactivated)
    await it_session.commit()
    await SqlaUserProfileVisibilityRepository(it_session).set_visibility(deactivated.id_, Visibility.PUBLIC)
    await it_session.commit()
    deactivated_username = deactivated.username.value

    answers = [
        await visitor.get(f"{PUBLIC_USER_PROFILES_ENDPOINT}{private}/"),
        await visitor.get(f"{PUBLIC_USER_PROFILES_ENDPOINT}{deactivated_username}/"),
        await visitor.get(f"{PUBLIC_USER_PROFILES_ENDPOINT}nobody-at-all/"),
        await visitor.get(f"{PUBLIC_USER_PROFILES_ENDPOINT}not%20a%20username!/"),
        await visitor.get(f"{PUBLIC_ORGANIZATION_PROFILES_ENDPOINT}{uuid4()}/"),
    ]

    assert [answer.status_code for answer in answers] == [404, 404, 404, 404, 404]
    assert len({answer.content for answer in answers}) == 1
    # The use case's own message: a missing route's generic 404 can't produce it.
    assert "Profile not found." in answers[0].text


@pytest.mark.story("PUB.D2.US.J1.A1")
@pytest.mark.story("PUB.D2.US.J1.A2")
async def test_journey_make_public_a_visitor_reads_it_make_private_the_visitor_gets_404(
    it_client: httpx2.AsyncClient,
    visitor: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    username = await _log_in_new_user(it_client, it_session, it_user_service)
    url = f"{PUBLIC_USER_PROFILES_ENDPOINT}{username}/"

    # Private from the start: the visitor finds nothing.
    before = await visitor.get(url)
    assert before.status_code == 404, before.text

    await _set_visibility(it_client, "public")
    shown = await visitor.get(url)
    assert shown.status_code == 200, shown.text
    assert shown.json()["username"] == username

    # Private again: from that moment the visitor gets 404 (PUB.D2.US.J1.A2).
    await _set_visibility(it_client, "private")
    after = await visitor.get(url)
    assert after.status_code == 404, after.text
