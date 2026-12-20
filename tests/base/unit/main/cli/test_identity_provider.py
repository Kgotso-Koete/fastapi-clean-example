import pytest

from app.base.core.common.entities.user import User
from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.ports.user_finder import UserFinder
from app.base.core.common.value_objects.email import Email
from app.base.core.common.value_objects.username import Username
from app.base.main.cli.identity_provider import (
    CliIdentityError,
    CliIdentityProvider,
    CliPassword,
    CliUsername,
)
from tests.base.unit.core.common.services.factories import create_raw_password, create_user, create_user_service
from tests.base.unit.core.common.services.stubs import CountingPasswordHasher, StubPasswordHasher

# Logging in to the CLI (docs/plans/user-stories/admin-user-stories.md).
pytestmark = pytest.mark.story("ADM.D3.AD.J4.A1")


class FakeUserFinder(UserFinder):
    """Returns a fixed user (or None), regardless of the username/email asked for.

    CliIdentityProvider only ever calls find_by_username, but find_by_email
    must still be implemented -- UserFinder is a Protocol with both as
    abstract methods, so a concrete subclass can't omit either one.
    """

    def __init__(self, user: User | None) -> None:
        self._user = user

    async def find_by_username(self, username: Username) -> User | None:
        return self._user

    async def find_by_email(self, email: Email) -> User | None:
        return self._user


async def test_returns_the_matching_user_id_for_correct_credentials() -> None:
    raw_password = create_raw_password()
    password_hash = await StubPasswordHasher().hash(raw_password)
    user = create_user(password_hash=password_hash)
    provider = CliIdentityProvider(
        username=CliUsername(user.username.value),
        password=CliPassword(raw_password.value.decode()),
        user_finder=FakeUserFinder(user),
        user_service=create_user_service(),
    )

    user_id = await provider.get_current_user_id()

    assert user_id == user.id_


async def test_raises_cli_identity_error_for_unknown_username() -> None:
    provider = CliIdentityProvider(
        username=CliUsername("does-not-exist"),
        # A password that meets the rules (docs/plans/17-security.md, Step 3c): one that breaks
        # them gets the rule's own message, for any username.
        password=CliPassword(create_raw_password().value.decode()),
        user_finder=FakeUserFinder(None),
        user_service=create_user_service(),
    )

    with pytest.raises(CliIdentityError):
        await provider.get_current_user_id()


async def test_raises_cli_identity_error_for_wrong_password() -> None:
    correct_password = create_raw_password()
    password_hash = await StubPasswordHasher().hash(correct_password)
    user = create_user(password_hash=password_hash)
    provider = CliIdentityProvider(
        username=CliUsername(user.username.value),
        password=CliPassword("definitely-the-wrong-one1"),
        user_finder=FakeUserFinder(user),
        user_service=create_user_service(),
    )

    with pytest.raises(CliIdentityError):
        await provider.get_current_user_id()


async def test_unknown_username_and_wrong_password_raise_the_same_message() -> None:
    """
    A different error message for "no such user" vs. "wrong password" would let
    someone enumerate valid usernames by watching which message they get back.
    """
    correct_password = create_raw_password()
    password_hash = await StubPasswordHasher().hash(correct_password)
    user = create_user(password_hash=password_hash)

    with pytest.raises(CliIdentityError) as unknown_username_exc:
        await CliIdentityProvider(
            username=CliUsername("does-not-exist"),
            # Meets the password rules (Step 3c), as in the test above.
            password=CliPassword(create_raw_password().value.decode()),
            user_finder=FakeUserFinder(None),
            user_service=create_user_service(),
        ).get_current_user_id()

    with pytest.raises(CliIdentityError) as wrong_password_exc:
        await CliIdentityProvider(
            username=CliUsername(user.username.value),
            password=CliPassword("definitely-the-wrong-one1"),
            user_finder=FakeUserFinder(user),
            user_service=create_user_service(),
        ).get_current_user_id()

    assert str(unknown_username_exc.value) == str(wrong_password_exc.value)


# SEC.D3.AT.J1.A3 (docs/plans/17-security.md, Step 3c), an abuse case: an attacker wants to find out
# which usernames exist through the CLI login, so that they aim their guessing at real accounts.
# Stopped by checking the password rules before the user is looked up, as the HTTP login does, and
# by spending the same password work when the username is unknown (Decision 60).


@pytest.mark.story("SEC.D3.AT.J1.A3")
async def test_a_rule_breaking_password_gets_the_same_message_whether_or_not_the_username_exists() -> None:
    # The rules used to be checked only once a user was found, so a short password printed the
    # rule for a real username and "Invalid username or password." for an unknown one.
    user = create_user()

    with pytest.raises(BusinessTypeError) as unknown_username_exc:
        await CliIdentityProvider(
            username=CliUsername("does-not-exist"),
            password=CliPassword("short"),
            user_finder=FakeUserFinder(None),
            user_service=create_user_service(),
        ).get_current_user_id()

    with pytest.raises(BusinessTypeError) as known_username_exc:
        await CliIdentityProvider(
            username=CliUsername(user.username.value),
            password=CliPassword("short"),
            user_finder=FakeUserFinder(user),
            user_service=create_user_service(),
        ).get_current_user_id()

    assert str(unknown_username_exc.value) == str(known_username_exc.value)


@pytest.mark.story("SEC.D3.AT.J1.A3")
async def test_an_unknown_username_costs_the_same_password_work_as_a_wrong_password() -> None:
    # bcrypt is slow on purpose, so the password work is what a login's time is made of: the same
    # count either way means the two answers take about as long.
    user = create_user(password_hash=await StubPasswordHasher().hash(create_raw_password()))
    wrong_password = CliPassword(create_raw_password().value.decode())
    unknown_username_hasher = CountingPasswordHasher()
    wrong_password_hasher = CountingPasswordHasher()

    with pytest.raises(CliIdentityError):
        await CliIdentityProvider(
            username=CliUsername("does-not-exist"),
            password=wrong_password,
            user_finder=FakeUserFinder(None),
            user_service=create_user_service(unknown_username_hasher),
        ).get_current_user_id()

    with pytest.raises(CliIdentityError):
        await CliIdentityProvider(
            username=CliUsername(user.username.value),
            password=wrong_password,
            user_finder=FakeUserFinder(user),
            user_service=create_user_service(wrong_password_hasher),
        ).get_current_user_id()

    assert unknown_username_hasher.operations == wrong_password_hasher.operations == 1
