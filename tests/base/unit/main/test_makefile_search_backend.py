"""
`make test-docker search=elasticsearch` (docs/plans/11-search.md, Step 9; Decision 13).

The search tests run against Elasticsearch only when asked: a narrower form of `make test-docker`,
like `unit=`. Without it, `make test-docker` starts no Elasticsearch, so the default run needs
nothing beyond Postgres, Redis and the worker (SCH.D4.OP.J1.A1). With it, the throwaway stack also
starts the `elasticsearch` service, and only the search test files run, with
SEARCH_BACKEND=elasticsearch, so they answer through the Elasticsearch adapters.

As in test_makefile_test_paths.py, these run `make -n` (print the commands, run nothing) against a
copy of the real Makefile in a temporary folder, beside fake test files.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.story("SCH.D4.OP.J1.A1"),
    # The Docker test image has no make, as test_makefile_test_paths.py explains.
    pytest.mark.skipif(
        not Path("/usr/bin/make").exists(),
        reason="make is not installed at /usr/bin/make (the Docker test image has none)",
    ),
]

# The repository root: this file is tests/base/unit/main/test_makefile_search_backend.py.
_REPO_ROOT = Path(__file__).resolve().parents[4]

_ACCOUNT_SEARCH_TEST = "tests/base/integration/with_infra/users/test_search_users.py"
_ORGANIZATION_SEARCH_TEST = "tests/modules/organizations/integration/with_infra/test_search_my_organizations.py"
_ANOTHER_TEST_FOLDER = "tests/base/integration/with_infra/account"


_MIGRATION_TESTS = "tests/base/integration/migrations"


def _workdir(tmp_path: Path) -> Path:
    # A fixed folder name: with no env.example beside it, the Makefile names the Docker project after
    # its folder, and pytest's own folder name holds the test's name, "elasticsearch" included.
    workdir = tmp_path / "repo"
    workdir.mkdir()
    shutil.copy(_REPO_ROOT / "Makefile", workdir / "Makefile")
    for test_file in (_ACCOUNT_SEARCH_TEST, _ORGANIZATION_SEARCH_TEST):
        (workdir / test_file).parent.mkdir(parents=True, exist_ok=True)
        (workdir / test_file).touch()
    (workdir / _ANOTHER_TEST_FOLDER).mkdir(parents=True, exist_ok=True)
    return workdir


# Every make call below is written out as literals, as in test_makefile_test_paths.py, so ruff's
# subprocess rules can see exactly what runs (S603, S607).


def test_the_default_run_starts_no_elasticsearch(tmp_path: Path) -> None:
    result = subprocess.run(
        ["/usr/bin/make", "-n", "test-docker-app"],
        cwd=_workdir(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "elasticsearch" not in result.stdout


def test_search_elasticsearch_starts_it_and_runs_only_the_search_tests_against_it(tmp_path: Path) -> None:
    result = subprocess.run(
        ["/usr/bin/make", "-n", "test-docker-app", "search=elasticsearch"],
        cwd=_workdir(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    up_line = next(line for line in result.stdout.splitlines() if " up -d " in line)
    assert "elasticsearch" in up_line
    assert "SEARCH_BACKEND=elasticsearch" in result.stdout
    assert _ACCOUNT_SEARCH_TEST in result.stdout
    assert _ORGANIZATION_SEARCH_TEST in result.stdout
    assert _ANOTHER_TEST_FOLDER not in result.stdout


def test_search_elasticsearch_leaves_out_the_migration_tests(tmp_path: Path) -> None:
    # The migrations don't depend on the search backend, and the full run already tests them. `make
    # -n` prints the recipe without running its `if`, so the test reads which paths it was given.
    workdir = _workdir(tmp_path)
    default_run = subprocess.run(
        ["/usr/bin/make", "-n", "test-docker-migrations"],
        cwd=workdir,
        capture_output=True,
        text=True,
        check=False,
    )
    search_run = subprocess.run(
        ["/usr/bin/make", "-n", "test-docker-migrations", "search=elasticsearch"],
        cwd=workdir,
        capture_output=True,
        text=True,
        check=False,
    )

    assert search_run.returncode == 0, search_run.stderr
    assert _MIGRATION_TESTS in default_run.stdout
    assert _MIGRATION_TESTS not in search_run.stdout


def test_any_other_search_backend_is_refused_before_anything_runs(tmp_path: Path) -> None:
    # Like an unknown unit=: a typo stops make with the known names, instead of quietly running
    # the default backend.
    result = subprocess.run(
        ["/usr/bin/make", "-n", "test-docker-app", "search=elastic"],
        cwd=_workdir(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert "Unknown search backend 'elastic'" in result.stderr
