"""
The bundled Elasticsearch keeps its data in a named volume, so the search index survives a recreate
(docs/plans/11-search.md, Decision 24; SCH.D4.OP.J1.A1).

Without it, every `make upd` (`--force-recreate`) or deploy started Elasticsearch empty, and search
answered 503 until someone ran `search reindex`. Elastic's production guide: "You should use a volume
bound to `/usr/share/elasticsearch/data`"
(https://www.elastic.co/docs/deploy-manage/deploy/self-managed/install-elasticsearch-docker-prod#always-bind-data-volumes).

The file is read as plain text, as test_docker_compose_ports.py does: no YAML library is one of the
app's dependencies.
"""

from pathlib import Path

import pytest

pytestmark = pytest.mark.story("SCH.D4.OP.J1.A1")

# The repository root: this file is tests/base/unit/main/test_docker_compose_elasticsearch_volume.py.
_REPO_ROOT = Path(__file__).resolve().parents[4]

_COMPOSE_LINES = (_REPO_ROOT / "docker-compose.yml").read_text().splitlines()


def _block(header: str, indent: int) -> list[str]:
    """The stripped lines under one header (such as `  elasticsearch:` or `volumes:`), up to the next
    line indented as little as the header."""
    start = _COMPOSE_LINES.index(header)
    block: list[str] = []
    for line in _COMPOSE_LINES[start + 1 :]:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and len(line) - len(line.lstrip()) <= indent:
            break
        block.append(stripped)
    return block


def test_elasticsearch_keeps_its_data_in_the_named_volume() -> None:
    assert "- elasticsearch_data:/usr/share/elasticsearch/data" in _block("  elasticsearch:", indent=2)


def test_the_named_volume_is_declared() -> None:
    assert "elasticsearch_data:" in _block("volumes:", indent=0)
