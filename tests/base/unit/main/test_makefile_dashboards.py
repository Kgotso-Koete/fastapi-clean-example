"""
The Elasticsearch dashboard among `make open-dashboards`' dashboards (docs/plans/11-search.md, Step 15;
Decision 23; SCH.D4.OP.J1.A3).

`elasticvue` is one of the names OPEN_DASHBOARDS may list, and its address follows ELASTICVUE_PORT,
read from env.example and .secrets like every other dashboard's port, with 8082 by default.

As in test_makefile_search_backend.py, these run `make -n` (print the commands, run nothing) against a
copy of the real Makefile in a temporary folder, so no browser opens.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.story("SCH.D4.OP.J1.A3"),
    # The Docker test image has no make, as test_makefile_test_paths.py explains.
    pytest.mark.skipif(
        not Path("/usr/bin/make").exists(),
        reason="make is not installed at /usr/bin/make (the Docker test image has none)",
    ),
]

# The repository root: this file is tests/base/unit/main/test_makefile_dashboards.py.
_REPO_ROOT = Path(__file__).resolve().parents[4]


def _workdir(tmp_path: Path, env_example: str = "") -> Path:
    # A fixed folder name, as in test_makefile_search_backend.py. The env.example here holds only what
    # a test puts in it, so the real one's values can't leak in.
    workdir = tmp_path / "repo"
    workdir.mkdir()
    shutil.copy(_REPO_ROOT / "Makefile", workdir / "Makefile")
    (workdir / "env.example").write_text(env_example)
    return workdir


# Every make call below is written out as literals, as in test_makefile_search_backend.py, so ruff's
# subprocess rules can see exactly what runs (S603, S607).


def test_elasticvue_opens_on_its_default_port(tmp_path: Path) -> None:
    result = subprocess.run(
        ["/usr/bin/make", "-n", "open-dashboards", "OPEN_DASHBOARDS=elasticvue"],
        cwd=_workdir(tmp_path),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "xdg-open http://localhost:8082" in result.stdout


def test_elasticvue_opens_on_the_port_elasticvue_port_names(tmp_path: Path) -> None:
    # The setting reaches the Makefile (AGENTS.md Clause 8.3(b)): the same port the compose file
    # publishes the dashboard on.
    result = subprocess.run(
        ["/usr/bin/make", "-n", "open-dashboards", "OPEN_DASHBOARDS=elasticvue"],
        cwd=_workdir(tmp_path, env_example="ELASTICVUE_PORT=9182\n"),
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "xdg-open http://localhost:9182" in result.stdout
