"""
The worker refuses to start in production with an unsafe setting (docs/plans/17-security.md,
Step 0b; Decisions 2, 20 and 22).

The worker container starts with `celery -A app.base.main.worker.celery_app:celery_app worker`,
and the first thing Celery does is import that module, which loads the settings and builds the
Celery app as it is imported. So the check runs there, and a refused import means the worker never
starts taking tasks: it sends emails, so EMAIL_USE_CONSOLE matters to it as much as to the web app.

The import runs in a separate Python process, because the module does its work only the first time
it is imported, and other tests in this run have usually imported it already. A separate process
starts fresh, like a new worker container. tests/base/unit/main/test_makefile_test_paths.py runs
commands the same way.
"""

import os
import subprocess
import sys

import pytest

from tests.base.unit.main.production_env import SAFE_PRODUCTION_ENV


@pytest.mark.story("SEC.D2.AT.J1.A1")
@pytest.mark.story("SEC.D2.AT.J1.A4")
@pytest.mark.story("SEC.D3.AT.J1.A1")
@pytest.mark.story("SEC.D7.OP.J1.A3")
@pytest.mark.story("SEC.D5.SY.J1.A2")
def test_the_worker_refuses_to_start_in_production_with_an_unsafe_setting() -> None:
    # This computer's environment (so Python finds the installed app), overlaid with a safe
    # production environment, except for one setting: COOKIE_SECURE=false. One unsafe setting is
    # enough to prove the check runs at start-up; which settings it refuses is pinned in
    # tests/base/unit/main/config/test_production_safety.py.
    env = {**os.environ, **SAFE_PRODUCTION_ENV, "COOKIE_SECURE": "false"}

    # sys.executable is the Python running these tests (the project's .venv), so the new process
    # imports the same installed app. -c runs the one line that follows, the same import Celery
    # does. capture_output keeps its output for the assertions; text=True reads it as text.
    finished = subprocess.run(
        [sys.executable, "-c", "import app.base.main.worker.celery_app"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )

    # A non-zero exit code is how a container tells Docker it failed to start. The error names the
    # setting, so the operator knows what to fix from the container's log alone.
    assert finished.returncode != 0
    assert "COOKIE_SECURE" in finished.stderr
