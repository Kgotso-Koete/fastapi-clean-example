"""
The disk storage lives on a named volume, outside the project folder (docs/plans/12-file-storage.md,
Decision 42; FIL.D7.OP.J1.A1).

The containers run as the user `runner`, and docker-compose.yml mounts the project folder over
/code, a folder `runner` can't write to on the host. So with STORAGE_BACKEND=local, the seed and
every upload failed with "Permission denied: '/code/var'", found by the simulated human checks
(no test writes through the running app's real folder). The files now live on the named volume
`file_storage`, at /srv/storage, in both the web app and the worker (which deletes an owner's files,
Decision 18). Docker fills a new volume from the image's folder at that path, ownership included,
so the Dockerfile makes that folder `runner`'s.

The files are read as plain text, as test_docker_compose_elasticsearch_volume.py does: no YAML
library is one of the app's dependencies.
"""

from pathlib import Path

import pytest

pytestmark = pytest.mark.story("FIL.D7.OP.J1.A1")

# The repository root: this file is tests/base/unit/main/test_docker_compose_file_storage_volume.py.
_REPO_ROOT = Path(__file__).resolve().parents[4]

_COMPOSE_LINES = (_REPO_ROOT / "docker-compose.yml").read_text().splitlines()
_DOCKERFILE_LINES = (_REPO_ROOT / "Dockerfile").read_text().splitlines()


def _block(header: str, indent: int) -> list[str]:
    """The stripped lines under one header (such as `  app:` or `volumes:`), up to the next line
    indented as little as the header."""
    start = _COMPOSE_LINES.index(header)
    block: list[str] = []
    for line in _COMPOSE_LINES[start + 1 :]:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and len(line) - len(line.lstrip()) <= indent:
            break
        block.append(stripped)
    return block


@pytest.mark.parametrize("service", ["  app:", "  worker:"])
def test_the_app_and_the_worker_keep_files_on_the_named_volume(service: str) -> None:
    block = _block(service, indent=2)

    assert "- file_storage:/srv/storage" in block
    assert "- STORAGE_LOCAL_ROOT=/srv/storage" in block


def test_the_named_volume_is_declared() -> None:
    assert "file_storage:" in _block("volumes:", indent=0)


def test_the_image_makes_the_storage_folder_runners() -> None:
    # Before USER runner, so the command runs as root; a new volume then takes this ownership.
    user_line = _DOCKERFILE_LINES.index("USER runner")

    assert "RUN mkdir -p /srv/storage && chown runner:root /srv/storage" in _DOCKERFILE_LINES[:user_line]
