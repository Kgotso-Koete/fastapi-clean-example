import random
import uuid
from datetime import UTC, datetime

from app.base.core.common.entities.types_ import UserId, UserPasswordHash, UserRole
from app.base.core.common.entities.user import User
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.phone_number import PhoneNumber
from app.base.core.common.value_objects.raw_password import RawPassword
from app.base.core.common.value_objects.username import Username
from app.base.core.common.value_objects.utc_datetime import UtcDatetime
from app.base.main.config.settings import SessionSettings
from app.base.outbound.auth_ctx.model import AuthSession, SessionId


def create_raw_user_id(value: uuid.UUID | None = None) -> uuid.UUID:
    return value if value is not None else uuid.uuid4()


def create_raw_username(value: str | None = None) -> str:
    return value if value is not None else f"user_{uuid.uuid4().hex[:8]}"


def create_raw_email(value: str | None = None) -> str:
    return value if value is not None else f"user_{uuid.uuid4().hex[:8]}@example.com"


def create_raw_phone_number(value: str | None = None) -> str:
    if value is not None:
        return value
    # Generate 9 random digits after country code 27
    return f"27{''.join(random.choices('0123456789', k=9))}"


def create_raw_password(value: str | None = None) -> str:
    # hex already has a letter+digit; append a special char to satisfy RawPassword's complexity rule
    return value if value is not None else f"{uuid.uuid4().hex}!"


def create_raw_password_hash(value: bytes | None = None) -> bytes:
    return value if value is not None else uuid.uuid4().bytes


def create_raw_now(value: datetime | None = None) -> datetime:
    if value is not None:
        UtcDatetime(value)
        return value
    return datetime.now(UTC)


def create_user(
    user_service: UserService,
    *,
    raw_user_id: uuid.UUID | None = None,
    raw_username: str | None = None,
    raw_email: str | None = None,
    raw_phone_number: str | None = None,
    raw_password_hash: bytes | None = None,
    role: UserRole = UserRole.USER,
    is_active: bool = True,
    raw_now: datetime | None = None,
) -> User:
    now = UtcDatetime(raw_now if raw_now is not None else create_raw_now())
    return user_service.create_user(
        user_id=UserId(raw_user_id if raw_user_id is not None else create_raw_user_id()),
        username=Username(raw_username if raw_username is not None else create_raw_username()),
        email=Email(raw_email if raw_email is not None else create_raw_email()),
        phone_number=PhoneNumber(raw_phone_number if raw_phone_number is not None else create_raw_phone_number()),
        password_hash=UserPasswordHash(
            raw_password_hash if raw_password_hash is not None else create_raw_password_hash()
        ),
        now=now,
        role=role,
        is_active=is_active,
    )


async def create_user_with_password(
    user_service: UserService,
    *,
    raw_user_id: uuid.UUID | None = None,
    raw_username: str | None = None,
    raw_email: str | None = None,
    raw_phone_number: str | None = None,
    raw_password: str | None = None,
    role: UserRole = UserRole.USER,
    is_active: bool = True,
    raw_now: datetime | None = None,
) -> User:
    now = UtcDatetime(raw_now if raw_now is not None else create_raw_now())
    return await user_service.create_user_with_raw_password(
        user_id=UserId(raw_user_id if raw_user_id is not None else create_raw_user_id()),
        username=Username(raw_username if raw_username is not None else create_raw_username()),
        email=Email(raw_email if raw_email is not None else create_raw_email()),
        phone_number=PhoneNumber(raw_phone_number if raw_phone_number is not None else create_raw_phone_number()),
        raw_password=RawPassword(raw_password if raw_password is not None else create_raw_password()),
        now=now,
        role=role,
        is_active=is_active,
    )


def create_super_admin(
    user_service: UserService,
    *,
    raw_user_id: uuid.UUID | None = None,
    raw_username: str | None = None,
    raw_password_hash: bytes | None = None,
    is_active: bool = True,
    raw_now: datetime | None = None,
) -> User:
    """System role is not assignable via UserService; create as USER, then promote.
    For a super admin who is only a target, never logged in as (the original
    author's factory; docs/plans/15-upstream-autumn-2026.md, Step 5)."""
    user = create_user(
        user_service,
        raw_user_id=raw_user_id,
        raw_username=raw_username,
        raw_password_hash=raw_password_hash,
        is_active=is_active,
        raw_now=raw_now,
    )
    user.role = UserRole.SUPER_ADMIN
    return user


async def create_super_admin_with_password(
    user_service: UserService,
    *,
    raw_user_id: uuid.UUID | None = None,
    raw_username: str | None = None,
    raw_email: str | None = None,
    raw_phone_number: str | None = None,
    raw_password: str | None = None,
    is_active: bool = True,
    raw_now: datetime | None = None,
) -> User:
    """System role is not assignable via UserService; create as USER, then promote."""
    user = await create_user_with_password(
        user_service,
        raw_user_id=raw_user_id,
        raw_username=raw_username,
        raw_email=raw_email,
        raw_phone_number=raw_phone_number,
        raw_password=raw_password,
        is_active=is_active,
        raw_now=raw_now,
    )
    user.role = UserRole.SUPER_ADMIN
    return user


def create_raw_session_id(value: str | None = None) -> str:
    return value if value is not None else uuid.uuid4().hex


def create_auth_session(
    *,
    raw_session_id: str | None = None,
    raw_user_id: uuid.UUID | None = None,
    raw_expiration: datetime | None = None,
    raw_created_at: datetime | None = None,
) -> AuthSession:
    """A login session row, added straight to the database, for tests that
    need a session belonging to someone other than the logged-in client (the
    original author's factory; docs/plans/15-upstream-autumn-2026.md, Step 5).
    Expires one default session TTL from now, and started now (its login, for
    the absolute lifetime of plan 17's Step 2b), unless told otherwise."""
    expiration = raw_expiration if raw_expiration is not None else create_raw_now() + SessionSettings().ttl
    created_at = raw_created_at if raw_created_at is not None else create_raw_now()
    return AuthSession(
        id_=SessionId(raw_session_id if raw_session_id is not None else create_raw_session_id()),
        user_id=UserId(raw_user_id if raw_user_id is not None else create_raw_user_id()),
        created_at=UtcDatetime(created_at),
        expiration=UtcDatetime(expiration),
    )
