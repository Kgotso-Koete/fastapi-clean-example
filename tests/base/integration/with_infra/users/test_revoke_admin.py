import httpx2
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserRole
from app.base.core.common.entities.user import User
from app.base.core.common.services.user import UserService
from tests.base.integration.with_infra.authentication import authenticate
from tests.base.integration.with_infra.factories import (
    create_raw_password,
    create_raw_user_id,
    create_super_admin,
    create_user,
    create_user_with_password,
)
from tests.base.integration.with_infra.users.constants import USERS_ENDPOINT

# A SUPER_ADMIN taking ADMIN away (docs/plans/user-stories/admin-user-stories.md).
pytestmark = pytest.mark.story("ADM.D2.AD.J3.A2")


async def test_returns_204_and_revokes_admin(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_super_admin: User,
    it_user_service: UserService,
) -> None:
    target = create_user(it_user_service, role=UserRole.ADMIN)
    it_session.add(target)
    await it_session.commit()

    r = await it_client.delete(f"{USERS_ENDPOINT}{target.id_}/roles/admin/")

    assert r.status_code == 204
    await it_session.refresh(target)
    assert target.role == UserRole.USER


async def test_returns_204_when_user_already_not_admin(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_super_admin: User,
    it_user_service: UserService,
) -> None:
    target = create_user(it_user_service, role=UserRole.USER)
    it_session.add(target)
    await it_session.commit()

    r = await it_client.delete(f"{USERS_ENDPOINT}{target.id_}/roles/admin/")

    assert r.status_code == 204
    await it_session.refresh(target)
    assert target.role == UserRole.USER


async def test_returns_401_when_not_authenticated(
    it_client: httpx2.AsyncClient,
) -> None:
    r = await it_client.delete(f"{USERS_ENDPOINT}{create_raw_user_id()}/roles/admin/")

    assert r.status_code == 401


async def test_returns_403_when_admin_role(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_admin: User,
    it_user_service: UserService,
) -> None:
    target = create_user(it_user_service, role=UserRole.ADMIN)
    it_session.add(target)
    await it_session.commit()

    r = await it_client.delete(f"{USERS_ENDPOINT}{target.id_}/roles/admin/")

    assert r.status_code == 403
    # A refused request leaves the target's role as it was: still an admin
    # (the original author's check; docs/plans/15-upstream-autumn-2026.md, Step 5, item 6).
    await it_session.refresh(target)
    assert target.role == UserRole.ADMIN


async def test_returns_403_when_user_role(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
) -> None:
    password = create_raw_password()
    user = await create_user_with_password(it_user_service, raw_password=password)
    target = create_user(it_user_service, role=UserRole.ADMIN)
    it_session.add_all([user, target])
    await it_session.commit()
    await authenticate(it_client, user.username.value, password)

    r = await it_client.delete(f"{USERS_ENDPOINT}{target.id_}/roles/admin/")

    assert r.status_code == 403
    # A refused request leaves the target's role as it was: still an admin
    # (the original author's check; docs/plans/15-upstream-autumn-2026.md, Step 5, item 6).
    await it_session.refresh(target)
    assert target.role == UserRole.ADMIN


# Also proves nobody can change a SUPER_ADMIN through the app.
@pytest.mark.story("ADM.D2.AD.J3.A3")
async def test_returns_403_when_super_admin_targets_super_admin(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_super_admin: User,
    it_user_service: UserService,
) -> None:
    # No one manages their own level, not even a super admin, so one can't
    # strip another's role, and nothing changes (the original author's test;
    # docs/plans/15-upstream-autumn-2026.md, Step 5, item 7).
    other_super_admin = create_super_admin(it_user_service)
    it_session.add(other_super_admin)
    await it_session.commit()

    r = await it_client.delete(f"{USERS_ENDPOINT}{other_super_admin.id_}/roles/admin/")

    assert r.status_code == 403
    await it_session.refresh(other_super_admin)
    assert other_super_admin.role == UserRole.SUPER_ADMIN


async def test_returns_404_when_user_not_found(
    it_client: httpx2.AsyncClient,
    it_super_admin: User,
) -> None:
    r = await it_client.delete(f"{USERS_ENDPOINT}{create_raw_user_id()}/roles/admin/")

    assert r.status_code == 404
