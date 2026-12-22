"""
`search reindex` through the real CLI (docs/plans/11-search.md, Step 12; Decision 20;
SCH.D4.OP.J1.A2): after an admin login, it rebuilds every search index from Postgres and prints,
as JSON like the other commands, the backend and what each index now holds.

On Elasticsearch it rebuilds base's accounts index, then Organizations' (each unit's rebuilder,
listed in its main/module.py); on Postgres there is nothing to rebuild, since Postgres keeps its own
indexes with the rows, and it says so with an empty list. That searches keep answering throughout
is tested on rebuild_index itself (tests/base/integration/with_infra/outbound/search_elasticsearch/).

The CLI runs its own asyncio.run(), so these are plain functions, as in the rest of this folder.
"""

import json
import os

import pytest
from click.testing import CliRunner

from app.base.core.common.entities.user import User
from app.base.main.cli.root_group import root_group

pytestmark = pytest.mark.story("SCH.D4.OP.J1.A2")

ON_ELASTICSEARCH = os.environ.get("SEARCH_BACKEND", "postgres") == "elasticsearch"


def _reindex(username: str, password: str) -> tuple[int, str]:
    result = CliRunner().invoke(root_group, ["--username", username, "--password", password, "search", "reindex"])
    return result.exit_code, result.output


@pytest.mark.skipif(not ON_ELASTICSEARCH, reason="runs only under `make test-docker search=elasticsearch`")
def test_an_admin_rebuilds_both_indexes_and_sees_what_each_holds(it_cli_admin: User, it_cli_raw_password: str) -> None:
    exit_code, output = _reindex(it_cli_admin.username.value, it_cli_raw_password)

    assert exit_code == 0, output
    # The only account is the admin running it, and there are no organizations yet.
    assert json.loads(output) == {
        "backend": "elasticsearch",
        "rebuilt": [
            {"index": "search_accounts", "documents": 1},
            {"index": "search_organizations", "documents": 0},
        ],
    }


@pytest.mark.skipif(ON_ELASTICSEARCH, reason="the Postgres answer; the Elasticsearch run has its own test")
def test_on_postgres_there_is_nothing_to_rebuild(it_cli_admin: User, it_cli_raw_password: str) -> None:
    exit_code, output = _reindex(it_cli_admin.username.value, it_cli_raw_password)

    assert exit_code == 0, output
    assert json.loads(output) == {"backend": "postgres", "rebuilt": []}


def test_a_user_who_isnt_an_admin_is_refused(it_cli_user: User, it_cli_raw_password: str) -> None:
    exit_code, output = _reindex(it_cli_user.username.value, it_cli_raw_password)

    assert exit_code != 0
    assert "Not authorized" in output


def test_it_needs_a_real_login(it_cli_admin: User) -> None:
    exit_code, output = _reindex(it_cli_admin.username.value, "definitely-the-wrong-one1!")

    assert exit_code != 0
    assert "Invalid username or password" in output
