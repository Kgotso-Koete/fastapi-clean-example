"""
The bundled LocalStack, a stand-in S3 for development (docs/plans/12-file-storage.md, Step 12;
Decisions 39 and 40; FIL.D7.OP.J1.A1).

- Behind its own "localstack" profile, which only LOCALSTACK_ENABLED=true switches on
  (scripts/makefile/docker_env.sh), so a stack without it never starts it.
- An exact image (AGENTS.md Clause 7.8), S3 only, with the human maintainer's auth token from
  .secrets: the current image needs one to start
  (https://docs.localstack.cloud/aws/getting-started/auth-token/).
- Presigned links checked like AWS's: "Start LocalStack with S3_SKIP_SIGNATURE_VALIDATION=0 to
  validate pre-signed URLs like AWS does" (https://docs.localstack.cloud/aws/services/s3/).
- One address for the app and the browser, s3.localhost.localstack.cloud:4566: a network alias gives
  it to the container inside Docker, and LocalStack's public DNS points it at this machine.
- The two buckets made by a start-up script, named by the settings docker_env.sh writes.

The file is read as plain text, as test_docker_compose_ports.py does: no YAML library is one of the
app's dependencies.
"""

from pathlib import Path

import pytest

pytestmark = pytest.mark.story("FIL.D7.OP.J1.A1")

# The repository root: this file is tests/base/unit/main/test_docker_compose_localstack.py.
_REPO_ROOT = Path(__file__).resolve().parents[4]

_COMPOSE_LINES = (_REPO_ROOT / "docker-compose.yml").read_text().splitlines()


def _localstack_block() -> list[str]:
    """The stripped lines of the `localstack` service, up to the next service."""
    start = _COMPOSE_LINES.index("  localstack:")
    block: list[str] = []
    for line in _COMPOSE_LINES[start + 1 :]:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and len(line) - len(line.lstrip()) <= 2:
            break
        block.append(stripped)
    return block


def test_localstack_starts_only_with_its_own_profile() -> None:
    assert 'profiles: ["localstack"]' in _localstack_block()


def test_localstack_is_an_exact_image_with_s3_only() -> None:
    block = _localstack_block()

    assert "image: localstack/localstack:2026.12.2" in block
    assert "- SERVICES=s3" in block


def test_localstack_reads_the_auth_token_from_the_secrets() -> None:
    # A default, so Compose still reads the file when the token isn't set (AGENTS.md Clause 7.9).
    assert "- LOCALSTACK_AUTH_TOKEN=${LOCALSTACK_AUTH_TOKEN:-}" in _localstack_block()


@pytest.mark.story("FIL.D5.AT.J2.A1")
def test_localstack_refuses_a_forged_or_expired_download_link() -> None:
    assert "- S3_SKIP_SIGNATURE_VALIDATION=0" in _localstack_block()


def test_the_app_and_the_browser_reach_it_at_one_address() -> None:
    block = _localstack_block()

    # Inside Docker, the alias; on this machine, the published port.
    assert "- s3.localhost.localstack.cloud" in block
    assert '- "127.0.0.1:4566:4566"' in block


def test_a_start_up_script_makes_the_two_buckets_the_settings_name() -> None:
    block = _localstack_block()

    assert "- ./scripts/localstack/create_buckets.py:/etc/localstack/init/ready.d/create_buckets.py:ro" in block
    assert "- STORAGE_S3_PUBLIC_BUCKET=${STORAGE_S3_PUBLIC_BUCKET:-}" in block
    assert "- STORAGE_S3_PRIVATE_BUCKET=${STORAGE_S3_PRIVATE_BUCKET:-}" in block
