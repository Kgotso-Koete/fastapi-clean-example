import pytest

from app.base.core.common.exceptions import BusinessTypeError
from app.base.core.common.value_objects.username import Username

# A username's rules apply when signing up and when editing a profile
# (docs/plans/user-stories/account-user-stories.md).
pytestmark = [pytest.mark.story("USR.D1.US.J1.A1"), pytest.mark.story("USR.D2.US.J3.A2")]


@pytest.mark.parametrize(
    "username",
    [
        pytest.param("a" * Username.MIN_LEN, id="min_len"),
        pytest.param("a" * Username.MAX_LEN, id="max_len"),
    ],
)
def test_accepts_boundary_length(username: str) -> None:
    Username(username)


@pytest.mark.parametrize(
    "username",
    [
        pytest.param("a" * (Username.MIN_LEN - 1), id="too_small_len"),
        pytest.param("a" * (Username.MAX_LEN + 1), id="too_big_len"),
    ],
)
def test_rejects_out_of_bounds_length(username: str) -> None:
    with pytest.raises(BusinessTypeError):
        Username(username)


@pytest.mark.parametrize(
    "username",
    [
        "username",
        "user.name",
        "user-name",
        "user_name",
        "user123",
        "user.name123",
        "u.ser-name123",
        "u-ser_name",
        "u-ser.name",
    ],
)
def test_accepts_correct_names(username: str) -> None:
    Username(username)


@pytest.mark.parametrize(
    "username",
    [
        ".username",
        "-username",
        "_username",
        "username.",
        "username-",
        "username_",
        "user..name",
        "user--name",
        "user__name",
        "user!name",
        "user@name",
        "user#name",
    ],
)
def test_rejects_incorrect_names(username: str) -> None:
    with pytest.raises(BusinessTypeError):
        Username(username)


# docs/plans/17-security.md, Step 3e. A username reaches the logs and alert emails, and SQL, so it
# can't carry a line break (SEC.D3.AT.J2.A2: a forged log line) or SQL text (SEC.D3.AT.J2.A1).
# Built before plan 17, so these pass on their first run: no RED possible.


@pytest.mark.story("SEC.D3.AT.J2.A2")
@pytest.mark.parametrize("username", ["peter\nparker", "peterparker\n", "peter\rparker"])
def test_rejects_a_line_break(username: str) -> None:
    with pytest.raises(BusinessTypeError):
        Username(username)


@pytest.mark.story("SEC.D3.AT.J2.A1")
@pytest.mark.parametrize("username", ["' OR 1=1 --", "admin'--", "x; DROP TABLE users"])
def test_rejects_sql_text(username: str) -> None:
    with pytest.raises(BusinessTypeError):
        Username(username)
