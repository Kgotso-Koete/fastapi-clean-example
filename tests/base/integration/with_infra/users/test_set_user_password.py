import httpx2
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserRole
from app.base.core.common.entities.user import User
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.raw_password import RawPassword
from tests.base.integration.with_infra.account.constants import PROFILE_ENDPOINT
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.csrf import follow_csrf_contract
from tests.base.integration.with_infra.factories import (
    create_raw_password,
    create_raw_user_id,
    create_super_admin,
    create_user,
    create_user_with_password,
)
from tests.base.integration.with_infra.users.constants import USERS_ENDPOINT

# An admin setting someone's password (docs/plans/user-stories/admin-user-stories.md).
pytestmark = pytest.mark.story("ADM.D1.AD.J2.A3")


async def test_returns_204_and_sets_password(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_admin: User,
    it_user_service: UserService,
) -> None:
    target = create_user(it_user_service)
    it_session.add(target)
    await it_session.commit()
    old_password_hash = target.password_hash
    new_password = create_raw_password()
    payload = {"password": new_password}

    r = await it_client.put(f"{USERS_ENDPOINT}{target.id_}/password/", json=payload)

    assert r.status_code == 204
    await it_session.refresh(target)
    assert target.password_hash != old_password_hash
    # The stored hash is of the NEW password, checked the way login checks it,
    # not merely "something changed" (the original author's check;
    # docs/plans/15-upstream-autumn-2026.md, Step 5, item 8).
    assert await it_user_service.is_password_valid(target, RawPassword(new_password))


async def test_returns_400_when_password_is_too_short(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_admin: User,
    it_user_service: UserService,
) -> None:
    target = create_user(it_user_service)
    it_session.add(target)
    await it_session.commit()
    payload = {"password": "x" * (RawPassword.MIN_LEN - 1)}

    r = await it_client.put(f"{USERS_ENDPOINT}{target.id_}/password/", json=payload)

    assert r.status_code == 400


async def test_returns_401_when_not_authenticated(
    it_client: httpx2.AsyncClient,
) -> None:
    payload = {"password": create_raw_password()}

    r = await it_client.put(f"{USERS_ENDPOINT}{create_raw_user_id()}/password/", json=payload)

    assert r.status_code == 401


async def test_returns_403_when_user_role(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    target = create_user(it_user_service)
    it_session.add_all([user, target])
    await it_session.commit()
    await authenticate(it_client, user.username.value, password)
    old_password_hash = target.password_hash
    payload = {"password": create_raw_password()}

    r = await it_client.put(f"{USERS_ENDPOINT}{target.id_}/password/", json=payload)

    assert r.status_code == 403
    # A refused request leaves the target's password as it was (the original
    # author's check; docs/plans/15-upstream-autumn-2026.md, Step 5, item 6).
    await it_session.refresh(target)
    assert target.password_hash == old_password_hash


async def test_returns_403_when_admin_targets_admin(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_admin: User,
    it_user_service: UserService,
) -> None:
    other_admin = create_user(it_user_service, role=UserRole.ADMIN)
    it_session.add(other_admin)
    await it_session.commit()
    old_password_hash = other_admin.password_hash
    payload = {"password": create_raw_password()}

    r = await it_client.put(f"{USERS_ENDPOINT}{other_admin.id_}/password/", json=payload)

    assert r.status_code == 403
    # A refused request leaves the target's password as it was (the original
    # author's check; docs/plans/15-upstream-autumn-2026.md, Step 5, item 6).
    await it_session.refresh(other_admin)
    assert other_admin.password_hash == old_password_hash


async def test_returns_204_and_sets_admin_password_when_super_admin(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_super_admin: User,
    it_user_service: UserService,
) -> None:
    # A super admin manages admins, one level below them (the original
    # author's test; docs/plans/15-upstream-autumn-2026.md, Step 5, item 7).
    target = create_user(it_user_service, role=UserRole.ADMIN)
    it_session.add(target)
    await it_session.commit()
    old_password_hash = target.password_hash
    new_password = create_raw_password()
    payload = {"password": new_password}

    r = await it_client.put(f"{USERS_ENDPOINT}{target.id_}/password/", json=payload)

    assert r.status_code == 204
    await it_session.refresh(target)
    assert target.password_hash != old_password_hash
    # The stored hash is of the NEW password, checked the way login checks it,
    # not merely "something changed" (the original author's check;
    # docs/plans/15-upstream-autumn-2026.md, Step 5, item 8).
    assert await it_user_service.is_password_valid(target, RawPassword(new_password))


# Also proves nobody can change a SUPER_ADMIN through the app.
@pytest.mark.story("ADM.D2.AD.J3.A3")
async def test_returns_403_when_super_admin_targets_super_admin(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_super_admin: User,
    it_user_service: UserService,
) -> None:
    # No one manages their own level, not even a super admin, and nothing
    # changes (the original author's test; docs/plans/15-upstream-autumn-2026.md,
    # Step 5, item 7).
    other_super_admin = create_super_admin(it_user_service)
    it_session.add(other_super_admin)
    await it_session.commit()
    old_password_hash = other_super_admin.password_hash
    payload = {"password": create_raw_password()}

    r = await it_client.put(f"{USERS_ENDPOINT}{other_super_admin.id_}/password/", json=payload)

    assert r.status_code == 403
    await it_session.refresh(other_super_admin)
    assert other_super_admin.password_hash == old_password_hash


async def test_returns_404_when_user_not_found(
    it_client: httpx2.AsyncClient,
    it_admin: User,
) -> None:
    payload = {"password": create_raw_password()}

    r = await it_client.put(f"{USERS_ENDPOINT}{create_raw_user_id()}/password/", json=payload)

    assert r.status_code == 404


# SEC.D4.AT.J1.A2 (docs/plans/17-security.md, Step 4f), an abuse case: an attacker wants to keep using
# an account after an admin has set a new password on it, so that the owner's call for help doesn't
# shut them out. The target's own client stands in for the attacker's browser, logged in before the
# admin acts.
@pytest.mark.story("SEC.D4.AT.J1.A2")
async def test_setting_a_password_ends_the_users_existing_session(
    it_client: httpx2.AsyncClient,
    it_fastapi_app: FastAPI,
    it_session: AsyncSession,
    it_admin: User,
    it_user_service: UserService,
) -> None:
    password = create_raw_password()
    target = await create_user_with_password(it_user_service, raw_password=password)
    it_session.add(target)
    await it_session.commit()
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=it_fastapi_app), base_url="http://test"
    ) as targets_client:
        await follow_csrf_contract(targets_client)
        await authenticate(targets_client, target.username.value, password)
        # The session works before the admin acts.
        assert (await targets_client.get(PROFILE_ENDPOINT)).status_code == 200

        r = await it_client.put(f"{USERS_ENDPOINT}{target.id_}/password/", json={"password": create_raw_password()})
        assert r.status_code == 204

        # The same session, the same request: ended, as for any session that has ended.
        assert (await targets_client.get(PROFILE_ENDPOINT)).status_code == 401
