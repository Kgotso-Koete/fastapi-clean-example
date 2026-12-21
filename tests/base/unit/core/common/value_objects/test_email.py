import pytest

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.email import Email

# An email address's rules apply when signing up and when editing a profile
# (docs/plans/user-stories/account-user-stories.md).
pytestmark = [pytest.mark.story("USR.D1.US.J1.A1"), pytest.mark.story("USR.D2.US.J3.A2")]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("user@example.com", "user@example.com"),
        ("USER@EXAMPLE.COM", "user@example.com"),
        ("  user@example.com  ", "user@example.com"),
        ("first.last@example.co.za", "first.last@example.co.za"),
        ("user+tag@example.com", "user+tag@example.com"),
        ("user_name@sub.example.com", "user_name@sub.example.com"),
    ],
)
def test_accepts_and_normalizes_valid_emails(raw: str, expected: str) -> None:
    assert Email(raw).value == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "no-at-sign.com",
        "@example.com",
        "user@",
        "user@@example.com",
        "user@example",
        "user@.com",
        "user@example..com",
        "user name@example.com",
    ],
)
def test_rejects_invalid_emails(raw: str) -> None:
    with pytest.raises(BusinessTypeError):
        Email(raw)


def test_rejects_too_long_email() -> None:
    local_part = "a" * Email.MAX_LEN
    with pytest.raises(BusinessTypeError):
        Email(f"{local_part}@example.com")


# docs/plans/17-security.md, Step 3e; SEC.D3.AT.J2.A2. An email address reaches the logs and alert
# emails, so it never holds a line break, which could forge a log line: one inside is refused, and
# one at an end is trimmed away with the other spaces. Built before plan 17: no RED possible.


@pytest.mark.story("SEC.D3.AT.J2.A2")
def test_rejects_a_line_break_inside() -> None:
    with pytest.raises(BusinessTypeError):
        Email("user@example.com\nINFO admin logged in")


@pytest.mark.story("SEC.D3.AT.J2.A2")
def test_trims_a_line_break_at_the_end() -> None:
    assert Email("user@example.com\r\n").value == "user@example.com"
