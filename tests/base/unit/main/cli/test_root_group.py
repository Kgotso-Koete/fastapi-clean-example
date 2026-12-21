"""
The CLI refuses to start in production with an unsafe setting (docs/plans/17-security.md,
Step 0b; Decisions 2, 20 and 22).

Every CLI command (`make cli args="..."`, `python -m app.base.main.cli ...`) goes through
root_group first, which builds the command's container from the settings. The check runs there,
before the container is built, so no command runs against production with an unsafe setting: the
CLI creates users, which sends a welcome email, so EMAIL_USE_CONSOLE matters to it too.
"""

import pytest
from click.testing import CliRunner

from app.base.main.cli.root_group import root_group
from app.base.main.config.production_safety import UnsafeProductionSettingsError
from tests.base.unit.main.production_env import SAFE_PRODUCTION_ENV


@pytest.mark.story("SEC.D2.AT.J1.A1")
@pytest.mark.story("SEC.D2.AT.J1.A4")
@pytest.mark.story("SEC.D3.AT.J1.A1")
@pytest.mark.story("SEC.D7.OP.J1.A3")
@pytest.mark.story("SEC.D5.SY.J1.A2")
def test_the_cli_refuses_to_start_in_production_with_an_unsafe_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    # A safe production environment, except for one setting: COOKIE_SECURE=false. One unsafe
    # setting is enough to prove the check runs at start-up; which settings it refuses is pinned in
    # tests/base/unit/main/config/test_production_safety.py.
    for name, value in {**SAFE_PRODUCTION_ENV, "COOKIE_SECURE": "false"}.items():
        monkeypatch.setenv(name, value)

    # The `users` group with no command after it. Click runs root_group's own start-up code (the
    # part that builds the container) before it looks at `users`, so this reaches start-up without
    # needing a database, which every real `users ...` command would. The username and password are
    # never checked: that only happens when a command first needs the current user.
    result = CliRunner().invoke(root_group, ["--username", "someone", "--password", "anything", "users"])

    # CliRunner catches whatever the CLI raised and keeps it on the result, as a terminal would
    # show it.
    assert isinstance(result.exception, UnsafeProductionSettingsError)
    assert "COOKIE_SECURE" in str(result.exception)
