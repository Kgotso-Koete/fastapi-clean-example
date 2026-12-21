"""
The CLI login says the same thing for a real and an unknown username (docs/plans/17-security.md,
Step 3c; SEC.D3.AT.J1.A3), through the real CLI and the real database.

SEC.D3.AT.J1.A3, an abuse case: an attacker wants to find out which usernames exist through the
CLI login, so that they aim their guessing at real accounts. The password rules used to be checked
only once a user was found, so a short password printed the rule for a real username and "Invalid
username or password." for an unknown one. Now the rules come first, as in the HTTP login, and an
unknown username costs the same password work as a wrong password.

Written after Step 3c's GREEN, so these tests passed on their first run: no RED possible. The unit
tests in tests/base/unit/main/cli/test_identity_provider.py were the RED.
"""

import pytest
from click.testing import CliRunner, Result

from app.base.core.common.entities.user import User
from app.base.main.cli.root_group import root_group

pytestmark = pytest.mark.story("SEC.D3.AT.J1.A3")

_UNKNOWN_USERNAME = "nobody-has-this"


def _cli_users_list(username: str, password: str) -> Result:
    # One CLI run, as an operator types it: log in, then list the users.
    return CliRunner().invoke(root_group, ["--username", username, "--password", password, "users", "list"])


@pytest.mark.parametrize(
    "password",
    [
        pytest.param("short", id="breaks_the_password_rules"),
        pytest.param("Wrong-Password-1", id="meets_the_rules_but_is_wrong"),
    ],
)
def test_a_real_and_an_unknown_username_get_the_same_answer(it_cli_admin: User, password: str) -> None:
    real = _cli_users_list(it_cli_admin.username.value, password)
    unknown = _cli_users_list(_UNKNOWN_USERNAME, password)

    # Refused both times, with the same words: the answer doesn't show which username is real.
    assert real.exit_code == unknown.exit_code == 1
    assert real.output == unknown.output
