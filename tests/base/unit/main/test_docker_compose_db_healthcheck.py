"""
Postgres gets about a minute to become healthy on a cold start (docs/plans/11-search.md, the human
checks' open item 4).

In the human checks, the first `make upd` after `make down` stopped with `container …-db_pg-1 is
unhealthy`: Postgres was still setting up its empty database when its health check gave up, after 5
probes 2 seconds apart (about 10 seconds). Compose "waits for healthchecks to pass on dependencies
marked with `service_healthy`" (https://docs.docker.com/reference/compose-file/workload-spec/#depends_on),
so the app waited for a check that had already given up. 30 probes, 2 seconds apart, allow about a
minute; a ready database still passes at the first probe, so a normal start is no slower.

Read as plain text, as test_docker_compose_ports.py does: no YAML library is one of the app's
dependencies.
"""

from pathlib import Path

import pytest

pytestmark = pytest.mark.story("SCH.D4.OP.J1.A1")

# The repository root: this file is tests/base/unit/main/test_docker_compose_db_healthcheck.py.
_REPO_ROOT = Path(__file__).resolve().parents[4]


def _db_pg_block() -> list[str]:
    lines = (_REPO_ROOT / "docker-compose.yml").read_text().splitlines()
    start = lines.index("  db_pg:")
    block: list[str] = []
    for line in lines[start + 1 :]:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and len(line) - len(line.lstrip()) <= 2:
            break
        block.append(stripped)
    return block


def test_postgres_is_probed_every_2_seconds_up_to_30_times() -> None:
    block = _db_pg_block()

    assert "interval: 2s" in block
    assert "retries: 30" in block
