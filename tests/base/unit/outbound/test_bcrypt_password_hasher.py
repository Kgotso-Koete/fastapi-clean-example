from functools import partial

import pytest

from app.base.outbound.adapters.bcrypt_password_hasher import BcryptPasswordHasher
from tests.base.unit.core.common.services.factories import create_raw_password


@pytest.mark.slow
@pytest.mark.asyncio
async def test_verifies_correct_password(
    bcrypt_password_hasher: partial[BcryptPasswordHasher],
) -> None:
    sut = bcrypt_password_hasher()
    pwd = create_raw_password()

    hashed = await sut.hash(pwd)

    assert await sut.verify(raw_password=pwd, hashed_password=hashed)


@pytest.mark.slow
@pytest.mark.asyncio
async def test_does_not_verify_incorrect_password(
    bcrypt_password_hasher: partial[BcryptPasswordHasher],
) -> None:
    sut = bcrypt_password_hasher()
    correct_pwd = create_raw_password("secure-pass1")
    incorrect_pwd = create_raw_password("bruteforce-1")

    hashed = await sut.hash(correct_pwd)

    assert not await sut.verify(raw_password=incorrect_pwd, hashed_password=hashed)


@pytest.mark.slow
@pytest.mark.asyncio
async def test_supports_passwords_longer_than_bcrypt_limit(
    bcrypt_password_hasher: partial[BcryptPasswordHasher],
) -> None:
    bcrypt_limit = 72
    sut = bcrypt_password_hasher()
    pwd = create_raw_password("x" * (bcrypt_limit + 1) + "1!")

    hashed = await sut.hash(pwd)

    assert await sut.verify(raw_password=pwd, hashed_password=hashed)


@pytest.mark.slow
@pytest.mark.asyncio
async def test_hashes_are_unique_for_same_password(
    bcrypt_password_hasher: partial[BcryptPasswordHasher],
) -> None:
    sut = bcrypt_password_hasher()
    pwd = create_raw_password()

    assert await sut.hash(pwd) != await sut.hash(pwd)


@pytest.mark.slow
@pytest.mark.asyncio
async def test_different_peppers_fail_verification(
    bcrypt_password_hasher: partial[BcryptPasswordHasher],
) -> None:
    pwd = create_raw_password()
    hasher1 = bcrypt_password_hasher(pepper=b"PepperA")
    hasher2 = bcrypt_password_hasher(pepper=b"PepperB")

    hashed = await hasher1.hash(pwd)

    assert await hasher1.verify(raw_password=pwd, hashed_password=hashed)
    assert not await hasher2.verify(raw_password=pwd, hashed_password=hashed)


# SEC.D4.AT.J1.A1 (docs/plans/17-security.md, Step 4g), an abuse case: an attacker wants to crack the
# passwords in a stolen copy of the database, so that they can log in as its users. Stopped by
# storing only bcrypt hashes, slow on purpose at the configured work factor, with a pepper kept
# outside the database mixed into every one. The tests above are marked `slow`, which pyproject.toml
# leaves out of every run (`-mnot(slow)`), so these run at bcrypt's smallest work factor, 4, where a
# hash takes milliseconds. Built before plan 17, so they pass on their first run: no RED possible.


@pytest.mark.story("SEC.D4.AT.J1.A1")
@pytest.mark.parametrize("work_factor", [4, 5])
async def test_stores_a_bcrypt_hash_at_the_configured_work_factor(
    bcrypt_password_hasher: partial[BcryptPasswordHasher], work_factor: int
) -> None:
    sut = bcrypt_password_hasher(work_factor=work_factor)

    hashed = await sut.hash(create_raw_password())

    # bcrypt writes its version and work factor at the start of every hash: "$2b$" then two digits,
    # so the cost an attacker faces is visible in each stored hash.
    assert hashed.startswith(f"$2b${work_factor:02d}$".encode())


@pytest.mark.story("SEC.D4.AT.J1.A1")
async def test_a_stolen_hash_is_useless_without_the_pepper(
    bcrypt_password_hasher: partial[BcryptPasswordHasher],
) -> None:
    # The pepper lives in the environment (PASSWORD_PEPPER), never in the database. Someone holding
    # only a copy of the database guesses without it, and even the right password then fails.
    pwd = create_raw_password()
    with_the_pepper = bcrypt_password_hasher(work_factor=4, pepper=b"the-real-pepper")
    without_it = bcrypt_password_hasher(work_factor=4, pepper=b"")

    hashed = await with_the_pepper.hash(pwd)

    assert await with_the_pepper.verify(raw_password=pwd, hashed_password=hashed)
    assert not await without_it.verify(raw_password=pwd, hashed_password=hashed)
    assert hashed.find(pwd.value) == -1  # the password itself appears nowhere in the hash
