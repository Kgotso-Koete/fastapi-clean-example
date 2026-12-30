"""
LOCALSTACK_ENABLED, the one switch for the bundled LocalStack (docs/plans/12-file-storage.md,
Step 12; Decision 40; FIL.D7.OP.J1.A1).

scripts/makefile/docker_env.sh builds .env from env.example and .secrets. With
LOCALSTACK_ENABLED=true it also starts the "localstack" profile and appends LocalStack's S3
settings last, so they win over anything earlier (.env is read last value wins). With it off,
nothing about LocalStack is written. It is for development only, so production refuses it.

These run the real script in a temporary folder, beside an env.example the test writes and stand-ins
for the observability templates the script also fills in.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.story("FIL.D7.OP.J1.A1"),
    pytest.mark.skipif(not Path("/bin/bash").exists(), reason="bash is not installed at /bin/bash"),
]

# The repository root: this file is tests/base/unit/main/test_docker_env_localstack.py.
_REPO_ROOT = Path(__file__).resolve().parents[4]

_TEMPLATES = (
    "observability/prometheus/prometheus.yml.template",
    "observability/grafana/provisioning/dashboards/dashboards.yml.template",
    "observability/grafana/provisioning/dashboards/app-overview.json.template",
)

# What a developer's .secrets might already hold: real-bucket settings LocalStack must override.
_SECRETS = "STORAGE_BACKEND=local\nSTORAGE_S3_ACCESS_KEY_ID=a-real-key-id\n"

# The other settings the script reads (it stops when one is missing), each at env.example's value.
_OTHER_SETTINGS = (
    "CELERY_ENABLED=true\nRATE_LIMIT_STORE=postgres\nSEARCH_BACKEND=postgres\nAPP_SERVICE_NAME=example-app\n"
)


def _run(tmp_path: Path, env_example: str) -> subprocess.CompletedProcess[str]:
    shutil.copy(_REPO_ROOT / "scripts/makefile/docker_env.sh", tmp_path / "docker_env.sh")
    for template in _TEMPLATES:
        (tmp_path / template).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / template).write_text("")
    (tmp_path / "env.example").write_text(_OTHER_SETTINGS + env_example)
    (tmp_path / ".secrets").write_text(_SECRETS)
    # Written out as literals, so ruff's subprocess rules can see exactly what runs (S603, S607).
    return subprocess.run(
        ["/bin/bash", "docker_env.sh"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )


def _settings(tmp_path: Path) -> dict[str, str]:
    """The .env as the app reads it: the last value of each name wins."""
    settings: dict[str, str] = {}
    for line in (tmp_path / ".env").read_text().splitlines():
        if line and not line.startswith("#") and "=" in line:
            name, value = line.split("=", 1)
            settings[name] = value
    return settings


def test_off_by_default_nothing_about_localstack_is_written(tmp_path: Path) -> None:
    result = _run(tmp_path, "ENVIRONMENT=development\nLOCALSTACK_ENABLED=false\n")

    assert result.returncode == 0, result.stderr
    settings = _settings(tmp_path)
    assert "localstack" not in settings["COMPOSE_PROFILES"]
    assert settings["STORAGE_BACKEND"] == "local"
    assert settings["STORAGE_S3_ACCESS_KEY_ID"] == "a-real-key-id"


def test_on_it_starts_localstack_and_its_s3_settings_win(tmp_path: Path) -> None:
    result = _run(tmp_path, "ENVIRONMENT=development\nLOCALSTACK_ENABLED=true\n")

    assert result.returncode == 0, result.stderr
    settings = _settings(tmp_path)
    assert "localstack" in settings["COMPOSE_PROFILES"].split(",")
    # One address for the app and the browser, path-style (Decision 40), and LocalStack's default
    # keys, which are no secret (https://docs.localstack.cloud/aws/services/s3/).
    assert {name: value for name, value in settings.items() if name.startswith("STORAGE_")} == {
        "STORAGE_BACKEND": "s3-compatible",
        "STORAGE_S3_ENDPOINT_URL": "http://s3.localhost.localstack.cloud:4566",
        "STORAGE_S3_REGION": "us-east-1",
        "STORAGE_S3_PUBLIC_BUCKET": "public-files",
        "STORAGE_S3_PRIVATE_BUCKET": "private-files",
        "STORAGE_S3_PUBLIC_BASE_URL": "http://s3.localhost.localstack.cloud:4566/public-files",
        "STORAGE_S3_ACCESS_KEY_ID": "test",
        "STORAGE_S3_SECRET_ACCESS_KEY": "test",
    }


def test_production_refuses_it(tmp_path: Path) -> None:
    # A stand-in S3 that anyone can read has no place in a deployment.
    result = _run(tmp_path, "ENVIRONMENT=production\nLOCALSTACK_ENABLED=true\n")

    assert result.returncode != 0
    assert "LOCALSTACK_ENABLED=true is for development only" in result.stderr
