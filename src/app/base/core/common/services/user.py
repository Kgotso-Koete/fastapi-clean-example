from app.base.core.common.entities.types_ import UserId, UserPasswordHash, UserRole
from app.base.core.common.entities.user import User
from app.base.core.common.events.user_registered import UserRegisteredEvent
from app.base.core.common.exceptions import (
    ActivationChangeNotPermittedError,
    RoleAssignmentNotPermittedError,
    RoleChangeNotPermittedError,
)
from app.base.core.common.ports.password_hasher import PasswordHasher
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.phone_number import PhoneNumber
from app.base.core.common.value_objects.raw_password import RawPassword
from app.base.core.common.value_objects.username import Username
from app.base.core.common.value_objects.utc_datetime import UtcDatetime


class UserService:
    def __init__(self, password_hasher: PasswordHasher) -> None:
        self._password_hasher = password_hasher

    def create_user(
        self,
        user_id: UserId,
        username: Username,
        email: Email,
        phone_number: PhoneNumber,
        password_hash: UserPasswordHash,
        *,
        now: UtcDatetime,
        role: UserRole = UserRole.USER,
        is_active: bool = True,
    ) -> User:
        if role.is_system:
            raise RoleAssignmentNotPermittedError
        user = User(
            id_=user_id,
            username=username,
            email=email,
            phone_number=phone_number,
            password_hash=password_hash,
            role=role,
            is_active=is_active,
            created_at=now,
            updated_at=now,
        )
        user.record_event(
            UserRegisteredEvent(
                occurred_at=now.value,
                user_id=user_id,
                username=username.value,
                email=email.value,
            )
        )
        return user

    async def create_user_with_raw_password(
        self,
        user_id: UserId,
        username: Username,
        email: Email,
        phone_number: PhoneNumber,
        raw_password: RawPassword,
        *,
        now: UtcDatetime,
        role: UserRole = UserRole.USER,
        is_active: bool = True,
    ) -> User:
        password_hash = await self._password_hasher.hash(raw_password)
        return self.create_user(
            user_id,
            username,
            email,
            phone_number,
            password_hash,
            now=now,
            role=role,
            is_active=is_active,
        )

    async def is_password_valid(self, user: User, raw_password: RawPassword) -> bool:
        return await self._password_hasher.verify(
            raw_password=raw_password,
            hashed_password=user.password_hash,
        )

    async def hash_password_for_timing(self, raw_password: RawPassword) -> None:
        """
        Spends the password work a login spends, for a login whose user doesn't exist
        (docs/plans/17-security.md, Steps 3c and 3d; Decision 60; SEC.D3.AT.J1.A3, A4).

        Checking a password is slow on purpose (bcrypt, about a quarter of a second). With no user
        there's no hash to check against, so without this a login for an unknown username answers
        in milliseconds and one with a wrong password in about 250 ms: a script timing the answers
        could list every real username. Hashing the typed password once, and throwing the result
        away, costs what checking it costs, as Django's login does for a user that doesn't exist
        (https://github.com/django/django/blob/9e2e5a31e2ef2e8673d3c2a38d2a391dbf42cf23/django/contrib/auth/__init__.py#L391-L399).
        It always uses the configured hasher, so a later change to its cost or pepper keeps both
        cases matched.
        """
        await self._password_hasher.hash(raw_password)

    async def change_password(
        self,
        user: User,
        raw_password: RawPassword,
        *,
        now: UtcDatetime,
    ) -> None:
        user.password_hash = await self._password_hasher.hash(raw_password)
        user.updated_at = now

    def set_role(
        self,
        user: User,
        *,
        now: UtcDatetime,
        is_admin: bool,
    ) -> bool:
        if user.role.is_system:
            raise RoleChangeNotPermittedError
        target_role = UserRole.ADMIN if is_admin else UserRole.USER
        if user.role == target_role:
            return False
        user.role = target_role
        user.updated_at = now
        return True

    def set_activation(
        self,
        user: User,
        *,
        now: UtcDatetime,
        is_active: bool,
    ) -> bool:
        if user.role.is_system:
            raise ActivationChangeNotPermittedError
        if user.is_active == is_active:
            return False
        user.is_active = is_active
        user.updated_at = now
        return True
