"""
The web app refuses to start in production with an unsafe setting (docs/plans/17-security.md,
Step 0b; Decisions 2, 20 and 22).

make_app_with_public_api() is what Docker's uvicorn line calls to build the web app
(docker-entrypoint.sh), so this is the first thing that runs when the web container starts. Like
`nginx -t` refusing to reload a broken config, it must stop right there, naming the problem,
before the app serves a single request.
"""

import pytest

from app.base.main.config.production_safety import UnsafeProductionSettingsError
from app.base.main.run_public_api import make_app_with_public_api
from tests.base.unit.main.production_env import SAFE_PRODUCTION_ENV


@pytest.mark.story("SEC.D2.AT.J1.A1")
@pytest.mark.story("SEC.D2.AT.J1.A4")
@pytest.mark.story("SEC.D3.AT.J1.A1")
@pytest.mark.story("SEC.D7.OP.J1.A3")
@pytest.mark.story("SEC.D5.SY.J1.A2")
def test_the_web_app_refuses_to_start_in_production_with_an_unsafe_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    # A safe production environment, except for one setting: COOKIE_SECURE=false, which would let
    # the browser send the session cookie over plain HTTP. One unsafe setting is enough to prove
    # the check runs at start-up; which settings it refuses is pinned in
    # tests/base/unit/main/config/test_production_safety.py.
    for name, value in {**SAFE_PRODUCTION_ENV, "COOKIE_SECURE": "false"}.items():
        monkeypatch.setenv(name, value)

    # Nothing is passed in by hand: the web app reads its settings from the environment, exactly
    # as it does in a real deployment.
    with pytest.raises(UnsafeProductionSettingsError, match="COOKIE_SECURE"):
        make_app_with_public_api()
