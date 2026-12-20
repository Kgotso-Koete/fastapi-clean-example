"""
The app's code can't run a shell command without `make check` failing (docs/plans/17-security.md,
Step 3h; Decision 66).

SEC.D3.AT.J2.A3, an abuse case: an attacker wants to get their input into a shell command, so that
they run commands on the server. If a route ever ran `os.system(f"convert {filename}")`, a filename
such as `photo.png; rm -rf /` would run the attacker's command too. The app runs no shell command
today, and ruff's flake8-bandit rules (the `"S"` group in pyproject.toml) refuse one if someone adds
it: S602 to S607 flag `subprocess` with `shell=True`, starting a process at all, `os.system`,
`os.popen` and their relatives. These tests make sure that guard can't be switched off quietly: the
group stays selected, and no part of the app's code is excused from it, except the one exception
named below.

Built before plan 17, so these tests pass on their first run: no RED possible.
"""

import tomllib
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.story("SEC.D3.AT.J2.A3")

# The repository root: this file is tests/base/unit/main/test_ruff_security_rules.py.
_REPO_ROOT = Path(__file__).resolve().parents[4]

# The rules that would catch a shell command (https://docs.astral.sh/ruff/rules/#flake8-bandit-s),
# plus the two codes that switch them all off at once.
_SHELL_RULES = {"S602", "S603", "S604", "S605", "S606", "S607"}
_SWITCHES_FOR_EVERY_SHELL_RULE = {"S", "S6", "S60", "ALL"}

# The one part of the app's code excused from every rule: Alembic's generated migrations, written by
# `make migration`, where no application logic belongs (AGENTS.md 4.7).
_KNOWN_EXCEPTIONS = {"src/app/base/outbound/persistence_sqla/alembic/**"}


def _ruff_lint_config() -> dict[str, Any]:
    with (_REPO_ROOT / "pyproject.toml").open("rb") as file:
        lint: dict[str, Any] = tomllib.load(file)["tool"]["ruff"]["lint"]
    return lint


def test_the_shell_rules_are_selected() -> None:
    selected = set(_ruff_lint_config()["select"])

    assert "S" in selected or _SHELL_RULES <= selected


def test_no_shell_rule_is_switched_off_for_every_file() -> None:
    ignored = set(_ruff_lint_config().get("ignore", []))

    assert not ignored & (_SHELL_RULES | _SWITCHES_FOR_EVERY_SHELL_RULE)


def test_no_part_of_the_apps_code_is_excused_from_the_shell_rules() -> None:
    per_file_ignores: dict[str, list[str]] = _ruff_lint_config().get("per-file-ignores", {})

    excused = {
        pattern
        for pattern, rules in per_file_ignores.items()
        if pattern.startswith("src/") and set(rules) & (_SHELL_RULES | _SWITCHES_FOR_EVERY_SHELL_RULE)
    }

    assert excused == _KNOWN_EXCEPTIONS
