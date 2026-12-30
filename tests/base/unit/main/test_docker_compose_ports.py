"""
Every port docker-compose.yml publishes listens on 127.0.0.1 only (docs/plans/17-security.md, Step
7d).

SEC.D7.AT.J1.A1, an abuse case: an attacker wants to connect straight to Postgres or Redis from
another machine, so that they read or change every row without going through the app. A port
written as "5432:5432" is published on every address the server has, so anyone on the internet who
finds it can connect: "Publishing container ports is insecure by default"
(https://docs.docker.com/engine/network/port-publishing/#publishing-ports). The server's firewall
doesn't save it either, because Docker routes those packets "before the firewall rules can be
applied, effectively ignoring your firewall configuration"
(https://docs.docker.com/engine/network/packet-filtering-firewalls/#docker-and-ufw). Written as
"127.0.0.1:5432:5432", "only the Docker host can access the published container port" (the first
link). These tests make sure no port loses its 127.0.0.1 quietly.

Every port was bound to 127.0.0.1 before plan 17, so on the host (make check) these tests pass on
their first run.
"""

from pathlib import Path

import pytest

pytestmark = pytest.mark.story("SEC.D7.AT.J1.A1")

# The repository root: this file is tests/base/unit/main/test_docker_compose_ports.py.
_REPO_ROOT = Path(__file__).resolve().parents[4]

_COMPOSE_FILE = _REPO_ROOT / "docker-compose.yml"

# What every published port has to start with: the host address, then a colon.
_LOCALHOST_ONLY = "127.0.0.1:"


def _published_ports() -> list[str]:
    """
    Every entry under a service's `ports:` key, as written, such as "127.0.0.1:${POSTGRES_PORT:-5432}:5432".

    The file is read as plain text, because no YAML library is one of the app's dependencies
    (pyproject.toml), and adding one for a single test isn't worth it. It reads the list form the
    file uses today, one `- "host:port"` line per port. Any other form fails the tests rather than
    slipping past them: a list written on one line (`ports: ["5432:5432"]`) is kept whole, starting
    with `[`, and the long form (`- target: 5432` and its `published:` line) keeps each of its lines,
    so none of them starts with 127.0.0.1.
    """
    ports: list[str] = []
    # The indent of the `ports:` line whose list we're reading, or None when we're outside one.
    ports_indent: int | None = None

    for line in _COMPOSE_FILE.read_text().splitlines():
        stripped = line.strip()
        # Blank lines and comments never end a list, and never are a port.
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())

        if ports_indent is not None and indent > ports_indent:
            # A line indented under `ports:`: one port, such as `- "127.0.0.1:5432:5432"`.
            ports.append(stripped.removeprefix("-").strip().strip('"'))
            continue

        # Any line not indented under `ports:` ends its list.
        ports_indent = None
        if stripped == "ports:":
            ports_indent = indent
        elif stripped.startswith("ports:"):
            # A list written on the same line: kept whole, so it fails the test below.
            ports.append(stripped.removeprefix("ports:").strip())

    return ports


def test_the_data_stores_ports_are_found() -> None:
    # Without this, a change to how the file is written could leave _published_ports() finding
    # nothing, and the test below would pass with nothing checked. Postgres and Redis are the two
    # data stores the story is about.
    ports = _published_ports()

    assert "127.0.0.1:${POSTGRES_PORT:-5432}:5432" in ports
    assert "127.0.0.1:${REDIS_PORT:-6379}:6379" in ports


@pytest.mark.story("SCH.D4.OP.J1.A1")
def test_elasticsearchs_port_is_found() -> None:
    # The optional search server (docs/plans/11-search.md, Step 9): found, so the test below checks
    # it too, and holds its whole index, so it must never listen on every address.
    assert "127.0.0.1:${ELASTICSEARCH_PORT:-9200}:9200" in _published_ports()


@pytest.mark.story("SCH.D4.OP.J1.A3")
def test_elasticvues_port_is_found() -> None:
    # The Elasticsearch dashboard (docs/plans/11-search.md, Step 15): on its own setting with a default,
    # like Redis Commander's, and found, so the test below makes sure it never listens on every
    # address. 8080 is the port the container serves on ("docker run -p 8080:8080",
    # https://github.com/cars10/elasticvue#docker).
    assert "127.0.0.1:${ELASTICVUE_PORT:-8082}:8080" in _published_ports()


@pytest.mark.story("FIL.D7.OP.J1.A1")
def test_localstacks_port_is_found() -> None:
    # The optional stand-in S3 (docs/plans/12-file-storage.md, Decision 40): found, so the test below
    # makes sure it never listens on every address. A fixed 4566, with no setting: the app and the
    # browser share one address, so the port on this machine must be the one inside Docker.
    assert "127.0.0.1:4566:4566" in _published_ports()


def test_every_published_port_listens_on_127_0_0_1_only() -> None:
    # Lists the offending entries, so a failure names the exact port that lost its 127.0.0.1.
    open_to_every_address = [port for port in _published_ports() if not port.startswith(_LOCALHOST_ONLY)]

    assert open_to_every_address == []
