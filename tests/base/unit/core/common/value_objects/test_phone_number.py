import pytest

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.phone_number import PhoneNumber

# A phone number's rules apply when signing up and when editing a profile
# (docs/plans/user-stories/account-user-stories.md).
pytestmark = [pytest.mark.story("USR.D1.US.J1.A1"), pytest.mark.story("USR.D2.US.J3.A2")]


@pytest.mark.parametrize(
    "raw",
    [
        "+27 83 123-4567",
        "083 (123) 4567",
        "2783_123[4567]",
        "0831234567",
        "27831234567",
        "+27831234567",
    ],
)
def test_normalizes_valid_numbers_to_country_code_format(raw: str) -> None:
    assert PhoneNumber(raw).value == "27831234567"


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "123",
        "12345678901234",
        "12831234567",  # 11 digits but wrong country code
        "083123456",  # local format, one digit too short
        "08312345678",  # local format, one digit too long
        "+44 20 7946 0958",  # non-SA number
    ],
)
def test_rejects_invalid_numbers(raw: str) -> None:
    with pytest.raises(BusinessTypeError):
        PhoneNumber(raw)


# docs/plans/17-security.md, Step 3e; SEC.D3.AT.J2.A2. A phone number reaches the logs and alert
# emails, so it never holds a line break, which could forge a log line: the number keeps only its
# digits. Built before plan 17: no RED possible.


@pytest.mark.story("SEC.D3.AT.J2.A2")
@pytest.mark.parametrize("raw", ["27821000011\r\n", "27821000011\nINFO admin logged in"])
def test_keeps_no_line_break(raw: str) -> None:
    # Everything but the digits is dropped, a forged log line after the number included.
    assert PhoneNumber(raw).value == "27821000011"
