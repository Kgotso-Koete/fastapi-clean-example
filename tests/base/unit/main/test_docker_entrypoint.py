"""
A failed start never reports success (docs/plans/11-search.md, the human checks' open item 3).

In human check 12 a mistyped SEARCH_BACKEND made the seed fail, and the app container was reported as
`exited with code 0`, so `restart: on-failure` never restarted it. docker-entrypoint.sh runs under
`set -e`, so a failing seed should end it with a non-zero code. This test runs the script on the host
with stand-ins for `alembic`, `python` and `uvicorn`, so it shows whether the script itself passes the
failure on, without Docker.
"""

import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.story("SCH.D4.OP.J1.A1")

# The repository root: this file is tests/base/unit/main/test_docker_entrypoint.py.
_REPO_ROOT = Path(__file__).resolve().parents[4]


def _stand_in(folder: Path, name: str, body: str) -> None:
    command = folder / name
    command.write_text(f"#!/bin/sh\n{body}\n")
    command.chmod(0o755)


@pytest.mark.skipif(not Path("/bin/bash").exists(), reason="needs /bin/bash")
def test_a_failing_seed_stops_the_start_with_a_failure_code_before_the_app_serves(tmp_path: Path) -> None:
    started = tmp_path / "uvicorn-started"
    _stand_in(tmp_path, "alembic", "exit 0")
    _stand_in(tmp_path, "python", "exit 1")  # the seed, failing as it did in human check 12
    _stand_in(tmp_path, "uvicorn", f"touch {started}")

    # Written out as literals, run from the repository root, so ruff's subprocess rules can see
    # exactly what runs (S603), as in test_makefile_search_backend.py.
    result = subprocess.run(
        ["/bin/bash", "docker-entrypoint.sh", "start"],
        cwd=_REPO_ROOT,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "SEED_DB_WITH_TEST_DATA": "true"},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert not started.exists()
