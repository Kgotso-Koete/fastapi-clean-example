"""
An unknown username and a wrong password look the same to whoever logs in over HTTP: the same
status, the same body and about the same time (docs/plans/17-security.md, Step 3d; Decision 60).

SEC.D3.AT.J1.A4, an abuse case: an attacker wants to find out which usernames exist through the
HTTP login, so that they aim their guessing at real accounts. The same message has always been
there; the time was not. Checking a password is slow on purpose (bcrypt, about a quarter of a
second), and an unknown username used to return before any password check, so it answered in
milliseconds: a script timing the answers could list every real username. Now an unknown username
hashes the typed password once and throws the result away, as Django does.

Timing a test run would be flaky, so these tests count the password work instead: the real app,
with the hasher swapped for one that counts each hash or verify. The same count means the same
cost, since each one is a full bcrypt run in production.
"""

import hashlib
from collections.abc import Sequence

import httpx2
import pytest
from dishka import Provider, Scope
from sqlalchemy.ext.asyncio import AsyncSession

from app.base.core.common.entities.types_ import UserPasswordHash
from app.base.core.common.ports.password_hasher import PasswordHasher
from app.base.core.common.services.user import UserService
from app.base.core.common.value_objects.raw_password import RawPassword
from tests.base.integration.with_infra.account.constants import LOG_IN_ENDPOINT
from tests.base.integration.with_infra.factories import (
    create_raw_email,
    create_raw_password,
    create_raw_username,
    create_user_with_password,
)

pytestmark = pytest.mark.story("SEC.D3.AT.J1.A4")


class _CountingPasswordHasher(PasswordHasher):
    """A fast stand-in for bcrypt (plain SHA-256) that counts the password work asked of it."""

    def __init__(self) -> None:
        self.operations = 0

    @staticmethod
    def _digest(raw_password: RawPassword) -> UserPasswordHash:
        return UserPasswordHash(hashlib.sha256(raw_password.value).digest())

    async def hash(self, raw_password: RawPassword) -> UserPasswordHash:
        self.operations += 1
        return self._digest(raw_password)

    async def verify(self, raw_password: RawPassword, hashed_password: UserPasswordHash) -> bool:
        self.operations += 1
        return self._digest(raw_password) == hashed_password


@pytest.fixture
def counting_password_hasher() -> _CountingPasswordHasher:
    return _CountingPasswordHasher()


@pytest.fixture
def it_di_overrides(counting_password_hasher: _CountingPasswordHasher) -> Sequence[Provider]:
    # Overrides the shared fixture: the whole app uses the counting hasher, so the users these
    # tests create and the logins they try go through the same one.
    provider = Provider()
    provider.provide(lambda: counting_password_hasher, provides=PasswordHasher, scope=Scope.APP)
    return (provider,)


async def _log_in_and_count(
    client: httpx2.AsyncClient, hasher: _CountingPasswordHasher, identifier: str, password: str
) -> tuple[httpx2.Response, int]:
    """One login attempt, with how much password work it cost."""
    before = hasher.operations
    response = await client.post(LOG_IN_ENDPOINT, json={"identifier": identifier, "password": password})
    return response, hasher.operations - before


@pytest.mark.parametrize("identify_by", ["username", "email"])
async def test_an_unknown_account_and_a_wrong_password_get_the_same_answer_for_the_same_work(
    identify_by: str,
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    counting_password_hasher: _CountingPasswordHasher,
) -> None:
    # The login takes a username or an email address, and each is looked up its own way, so both
    # are tried.
    user = await create_user_with_password(it_user_service)
    it_session.add(user)
    await it_session.commit()
    known = user.username.value if identify_by == "username" else user.email.value
    unknown = create_raw_username() if identify_by == "username" else create_raw_email()

    unknown_account, unknown_account_work = await _log_in_and_count(
        it_client, counting_password_hasher, unknown, create_raw_password()
    )
    wrong_password, wrong_password_work = await _log_in_and_count(
        it_client, counting_password_hasher, known, create_raw_password()
    )

    assert unknown_account.status_code == wrong_password.status_code == 401
    assert unknown_account.json() == wrong_password.json()
    assert unknown_account_work == wrong_password_work == 1


async def test_an_inactive_account_with_a_wrong_password_gets_the_same_answer_as_an_unknown_one(
    it_client: httpx2.AsyncClient,
    it_session: AsyncSession,
    it_user_service: UserService,
    counting_password_hasher: _CountingPasswordHasher,
) -> None:
    # The inactive account's own message appears only after the right password, so a guess at an
    # inactive account learns nothing more than a guess at a name nobody has.
    inactive = await create_user_with_password(it_user_service, is_active=False)
    it_session.add(inactive)
    await it_session.commit()

    inactive_account, _ = await _log_in_and_count(
        it_client, counting_password_hasher, inactive.username.value, create_raw_password()
    )
    unknown_account, _ = await _log_in_and_count(
        it_client, counting_password_hasher, create_raw_username(), create_raw_password()
    )

    assert inactive_account.status_code == unknown_account.status_code == 401
    assert inactive_account.json() == unknown_account.json()
