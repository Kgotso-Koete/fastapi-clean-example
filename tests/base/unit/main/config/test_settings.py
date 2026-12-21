from datetime import timedelta

import pytest

from app.base.main.config.settings import PasswordHasherSettings, SessionSettings


@pytest.mark.parametrize(
    ("ttl_min", "expected"),
    [
        pytest.param(1, timedelta(minutes=1), id="boundary"),
        pytest.param(5, timedelta(minutes=5), id="ordinary"),
    ],
)
def test_ttl_property_builds_timedelta(ttl_min: int, expected: timedelta) -> None:
    sut = SessionSettings(TTL_MIN=ttl_min)

    assert sut.ttl == expected


@pytest.mark.story("SEC.D4.AT.J1.A1")
def test_passwords_are_hashed_at_bcrypt_work_factor_11_by_default() -> None:
    # docs/plans/17-security.md, Step 4g. Each step up doubles the work of every guess; OWASP's
    # Password Storage Cheat Sheet asks for at least 10. Built before plan 17: no RED possible.
    sut = PasswordHasherSettings(PEPPER="p" * 32)

    assert sut.WORK_FACTOR == 11
