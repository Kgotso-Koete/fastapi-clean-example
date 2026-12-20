import pytest

from app.base.core.common.entities.types_ import UserRole
from app.base.core.common.entities.user import User
from app.base.core.common.events.user_registered import UserRegisteredEvent
from app.base.core.common.exceptions import (
    ActivationChangeNotPermittedError,
    RoleAssignmentNotPermittedError,
    RoleChangeNotPermittedError,
)
from tests.base.unit.core.common.services.factories import (
    create_email,
    create_now,
    create_password_hash,
    create_phone_number,
    create_raw_password,
    create_super_user,
    create_user,
    create_user_id,
    create_user_service,
    create_username,
)
from tests.base.unit.core.common.services.mock_types import PasswordHasherMock


# The story markers below map each test to the account and admin stories it proves
# (docs/plans/user-stories/account-user-stories.md, admin-user-stories.md).
@pytest.mark.story("USR.D1.US.J1.A1")
@pytest.mark.story("USR.D1.SY.J1.A1")
@pytest.mark.story("ADM.D1.AD.J1.A1")
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "role",
    [UserRole.USER, UserRole.ADMIN],
)
async def test_creates_active_user_with_hashed_password(
    role: UserRole,
    password_hasher: PasswordHasherMock,
) -> None:
    sut = create_user_service(password_hasher=password_hasher)
    user_id = create_user_id()
    username = create_username()
    email = create_email()
    phone_number = create_phone_number()
    raw_password = create_raw_password()
    expected_hash = create_password_hash()
    created_at = create_now()
    password_hasher.hash.return_value = expected_hash

    user = await sut.create_user_with_raw_password(
        user_id=user_id,
        username=username,
        email=email,
        phone_number=phone_number,
        raw_password=raw_password,
        now=created_at,
        role=role,
    )

    assert isinstance(user, User)
    assert user.id_ == user_id
    assert user.username == username
    assert user.password_hash == expected_hash
    assert user.role == role
    assert user.is_active is True
    assert user.created_at == created_at
    assert user.updated_at == created_at

    events = user.collect_events()
    assert len(events) == 1
    event = events[0]
    assert isinstance(event, UserRegisteredEvent)
    assert event.user_id == user_id
    assert event.username == username.value
    assert event.email == email.value
    assert event.occurred_at == created_at.value


@pytest.mark.story("ADM.D1.AD.J1.A1")
@pytest.mark.asyncio
async def test_creates_inactive_user_if_specified(password_hasher: PasswordHasherMock) -> None:
    sut = create_user_service(password_hasher=password_hasher)
    user_id = create_user_id()
    username = create_username()
    email = create_email()
    phone_number = create_phone_number()
    raw_password = create_raw_password()
    created_at = create_now()
    password_hasher.hash.return_value = create_password_hash()

    user = await sut.create_user_with_raw_password(
        user_id=user_id,
        username=username,
        email=email,
        phone_number=phone_number,
        raw_password=raw_password,
        now=created_at,
        is_active=False,
    )

    assert not user.is_active
    assert user.created_at == created_at
    assert user.updated_at == created_at


@pytest.mark.story("ADM.D1.AD.J1.A1")
@pytest.mark.story("ADM.D2.AD.J3.A3")
@pytest.mark.asyncio
async def test_fails_to_create_user_with_unassignable_role() -> None:
    sut = create_user_service()
    user_id = create_user_id()
    username = create_username()
    email = create_email()
    phone_number = create_phone_number()
    raw_password = create_raw_password()

    with pytest.raises(RoleAssignmentNotPermittedError):
        await sut.create_user_with_raw_password(
            user_id=user_id,
            username=username,
            email=email,
            phone_number=phone_number,
            raw_password=raw_password,
            now=create_now(),
            role=UserRole.SUPER_ADMIN,
        )


@pytest.mark.story("USR.D1.US.J2.A1")
@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("password", "expected"),
    [
        pytest.param("test-password1", True, id="valid"),
        pytest.param("wrong-password1", False, id="invalid"),
    ],
)
async def test_checks_password_authenticity(password: str, expected: bool) -> None:
    sut = create_user_service()
    user = await sut.create_user_with_raw_password(
        user_id=create_user_id(),
        username=create_username(),
        email=create_email(),
        phone_number=create_phone_number(),
        raw_password=create_raw_password("test-password1"),
        now=create_now(),
    )

    assert await sut.is_password_valid(user, create_raw_password(password)) is expected


@pytest.mark.asyncio
@pytest.mark.story("SEC.D3.AT.J1.A3")
@pytest.mark.story("SEC.D3.AT.J1.A4")
async def test_hash_password_for_timing_hashes_the_password_once(password_hasher: PasswordHasherMock) -> None:
    # docs/plans/17-security.md, Steps 3c and 3d (Decision 60): a login whose username doesn't
    # exist has no hash to check the password against, so it hashes the typed password once, as
    # Django does, and throws the result away. That costs what checking a real password costs, so
    # an attacker can't tell the two cases apart by how long the answer takes.
    sut = create_user_service(password_hasher=password_hasher)
    raw_password = create_raw_password()

    await sut.hash_password_for_timing(raw_password)

    password_hasher.hash.assert_awaited_once_with(raw_password)


@pytest.mark.story("USR.D2.US.J3.A3")
@pytest.mark.story("ADM.D1.AD.J2.A3")
@pytest.mark.asyncio
async def test_changes_password() -> None:
    sut = create_user_service()
    old_raw = create_raw_password()
    created_at = create_now()
    user = await sut.create_user_with_raw_password(
        user_id=create_user_id(),
        username=create_username(),
        email=create_email(),
        phone_number=create_phone_number(),
        raw_password=old_raw,
        now=created_at,
    )
    initial_hash = user.password_hash
    new_raw = create_raw_password()
    updated_at = create_now()

    await sut.change_password(user, new_raw, now=updated_at)

    assert user.password_hash != initial_hash
    assert await sut.is_password_valid(user, new_raw) is True
    assert await sut.is_password_valid(user, old_raw) is False
    assert user.created_at == created_at
    assert user.updated_at == updated_at


@pytest.mark.story("ADM.D2.AD.J3.A1")
@pytest.mark.story("ADM.D2.AD.J3.A2")
@pytest.mark.parametrize(
    ("initial_role", "target_is_admin", "expected_role"),
    [
        pytest.param(UserRole.USER, True, UserRole.ADMIN, id="user_to_admin"),
        pytest.param(UserRole.ADMIN, False, UserRole.USER, id="admin_to_user"),
    ],
)
def test_set_role_changes_role_when_needed(
    initial_role: UserRole,
    target_is_admin: bool,
    expected_role: UserRole,
) -> None:
    sut = create_user_service()
    created_at = create_now()
    user = create_user(role=initial_role, now=created_at)
    updated_at = create_now()

    result = sut.set_role(user, now=updated_at, is_admin=target_is_admin)

    assert result is True
    assert user.role == expected_role
    assert user.created_at == created_at
    assert user.updated_at == updated_at


@pytest.mark.story("ADM.D2.AD.J3.A1")
@pytest.mark.story("ADM.D2.AD.J3.A2")
@pytest.mark.parametrize(
    ("role", "is_admin"),
    [
        pytest.param(UserRole.USER, False, id="already_user"),
        pytest.param(UserRole.ADMIN, True, id="already_admin"),
    ],
)
def test_set_role_does_nothing_when_already_in_target_role(
    role: UserRole,
    is_admin: bool,
) -> None:
    sut = create_user_service()
    created_at = create_now()
    user = create_user(role=role, now=created_at)
    attempt_at = create_now()

    result = sut.set_role(user, now=attempt_at, is_admin=is_admin)

    assert result is False
    assert user.role == role
    assert user.created_at == created_at
    assert user.updated_at == created_at


@pytest.mark.story("ADM.D2.AD.J3.A3")
@pytest.mark.parametrize(
    "is_admin",
    [True, False],
)
def test_preserves_super_admin_role(is_admin: bool) -> None:
    sut = create_user_service()
    created_at = create_now()
    user = create_super_user(now=created_at)

    with pytest.raises(RoleChangeNotPermittedError):
        sut.set_role(user, now=create_now(), is_admin=is_admin)

    assert user.role == UserRole.SUPER_ADMIN
    assert user.updated_at == created_at


@pytest.mark.story("ADM.D1.AD.J2.A1")
@pytest.mark.story("ADM.D1.AD.J2.A2")
@pytest.mark.parametrize(
    ("initial_state", "target_state"),
    [
        pytest.param(True, False, id="active_to_inactive"),
        pytest.param(False, True, id="inactive_to_active"),
    ],
)
def test_set_activation_changes_state_when_needed(
    initial_state: bool,
    target_state: bool,
) -> None:
    sut = create_user_service()
    created_at = create_now()
    user = create_user(is_active=initial_state, now=created_at)
    updated_at = create_now()

    result = sut.set_activation(user, now=updated_at, is_active=target_state)

    assert result is True
    assert user.is_active is target_state
    assert user.created_at == created_at
    assert user.updated_at == updated_at


@pytest.mark.story("ADM.D1.AD.J2.A1")
@pytest.mark.story("ADM.D1.AD.J2.A2")
@pytest.mark.parametrize(
    "state",
    [
        pytest.param(True, id="already_active"),
        pytest.param(False, id="already_inactive"),
    ],
)
def test_set_activation_does_nothing_when_already_in_target_state(state: bool) -> None:
    sut = create_user_service()
    created_at = create_now()
    user = create_user(is_active=state, now=created_at)
    attempt_at = create_now()

    result = sut.set_activation(user, now=attempt_at, is_active=state)

    assert result is False
    assert user.is_active is state
    assert user.created_at == created_at
    assert user.updated_at == created_at


@pytest.mark.story("ADM.D2.AD.J3.A3")
@pytest.mark.parametrize(
    "is_active",
    [True, False],
)
def test_preserves_system_user_activation_state(is_active: bool) -> None:
    sut = create_user_service()
    created_at = create_now()
    user = create_super_user(now=created_at, is_active=is_active)

    with pytest.raises(ActivationChangeNotPermittedError):
        sut.set_activation(user, now=create_now(), is_active=not is_active)

    assert user.is_active is is_active
    assert user.updated_at == created_at
