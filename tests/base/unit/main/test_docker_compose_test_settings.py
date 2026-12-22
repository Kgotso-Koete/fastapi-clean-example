"""
The throwaway test stack searches on Postgres unless `search=elasticsearch` asks otherwise
(docs/plans/11-search.md, Step 15; SCH.D4.OP.J1.A1: "`make test-docker` needs no Elasticsearch").

The test stack takes its settings from .env, which `make` builds from env.example and .secrets. During
the plan's Elasticsearch human checks .secrets says SEARCH_BACKEND=elasticsearch, so without a pin a
plain `make test-docker` would aim the tests at an Elasticsearch that run never starts.
docker-compose.test.yml pins it, the way it already pins EMAIL_USE_CONSOLE: a service's `environment:`
beats its `env_file:`, and `docker compose run -e`, which `search=elasticsearch` uses, beats both
(https://docs.docker.com/compose/how-tos/environment-variables/envvars-precedence/).
"""

from pathlib import Path

import pytest

pytestmark = pytest.mark.story("SCH.D4.OP.J1.A1")

# The repository root: this file is tests/base/unit/main/test_docker_compose_test_settings.py.
_REPO_ROOT = Path(__file__).resolve().parents[4]

_TEST_COMPOSE_FILE = _REPO_ROOT / "docker-compose.test.yml"


def _service_block(name: str) -> list[str]:
    """
    The lines of one service in docker-compose.test.yml, read as plain text, as
    test_docker_compose_ports.py does (no YAML library is one of the app's dependencies): from the
    service's own `  name:` line to the next line indented as little.
    """
    lines = _TEST_COMPOSE_FILE.read_text().splitlines()
    start = lines.index(f"  {name}:")
    block: list[str] = []
    for line in lines[start + 1 :]:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and len(line) - len(line.lstrip()) <= 2:
            break
        block.append(stripped)
    return block


@pytest.mark.parametrize("service", ["app", "worker"])
def test_the_test_stack_searches_on_postgres_whatever_secrets_says(service: str) -> None:
    # Both: the tests run in `app`, and the worker runs the index handlers the tests' events queue.
    assert 'SEARCH_BACKEND: "postgres"' in _service_block(service)
