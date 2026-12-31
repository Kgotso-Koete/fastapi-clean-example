from typing import Final

import httpx2
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserId
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.visibility import Visibility
from app.base.outbound.persistence_sqla.mappings.user_profile_visibility import user_profile_visibilities_table
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.csrf import CSRF_HEADER
from tests.base.integration.with_infra.factories import create_raw_password, create_user_with_password

# ChangeMyProfileVisibility end to end (docs/plans/18-public-profiles.md, Step 10):
# PUT /api/v1/account/profile/visibility/, through the real HTTP stack, DI container and Postgres.
pytestmark = [pytest.mark.story("PUB.D2.US.J1.A1"), pytest.mark.story("PUB.D2.US.J1.A2")]

PROFILE_VISIBILITY_ENDPOINT: Final[str] = "/api/v1/account/profile/visibility/"


async def _log_in_new_user(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> UserId:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(user)
    await it_session.commit()
    await authenticate(it_client, user.username.value, password)
    return user.id_


async def _stored(it_session: AsyncSession, user_id: UserId) -> list[Visibility]:
    # Read straight from Postgres: one row at most, none until the person first chooses.
    rows = await it_session.execute(
        select(user_profile_visibilities_table.c.visibility).where(user_profile_visibilities_table.c.user_id == user_id)
    )
    return list(rows.scalars())


async def test_a_person_makes_their_profile_public_then_private_and_each_is_stored(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user_id = await _log_in_new_user(it_client, it_session, it_user_service)

    made_public = await it_client.put(PROFILE_VISIBILITY_ENDPOINT, json={"visibility": "public"})

    assert made_public.status_code == 200, made_public.text
    assert made_public.json() == {"visibility": "public"}
    assert await _stored(it_session, user_id) == [Visibility.PUBLIC]

    made_private = await it_client.put(PROFILE_VISIBILITY_ENDPOINT, json={"visibility": "private"})

    assert made_private.status_code == 200, made_private.text
    assert made_private.json() == {"visibility": "private"}
    assert await _stored(it_session, user_id) == [Visibility.PRIVATE]


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"visibility": "everyone"}, id="unknown_value"),
        pytest.param({"visibility": "PUBLIC"}, id="wrong_case"),
        pytest.param({}, id="missing"),
    ],
)
async def test_any_other_value_is_422_and_nothing_is_stored(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    body: dict[str, str],
) -> None:
    user_id = await _log_in_new_user(it_client, it_session, it_user_service)

    r = await it_client.put(PROFILE_VISIBILITY_ENDPOINT, json=body)

    assert r.status_code == 422, r.text
    assert await _stored(it_session, user_id) == []


@pytest.mark.story("PUB.D3.AT.J1.A4")
async def test_without_the_csrf_token_it_is_403_and_nothing_is_stored(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    user_id = await _log_in_new_user(it_client, it_session, it_user_service)
    del it_client.headers[CSRF_HEADER]

    r = await it_client.put(PROFILE_VISIBILITY_ENDPOINT, json={"visibility": "public"})

    assert r.status_code == 403, r.text
    assert await _stored(it_session, user_id) == []


async def test_logged_out_it_is_401(it_client: httpx2.AsyncClient) -> None:
    r = await it_client.put(PROFILE_VISIBILITY_ENDPOINT, json={"visibility": "public"})

    assert r.status_code == 401, r.text
