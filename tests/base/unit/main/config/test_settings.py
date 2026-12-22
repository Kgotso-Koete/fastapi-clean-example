from datetime import timedelta

import pytest
from pydantic import ValidationError

from app.base.main.config.settings import (
    ElasticsearchSettings,
    PasswordHasherSettings,
    SearchSettings,
    SessionSettings,
)


@pytest.mark.parametrize(
    ("ttl_min", "expected"),
    [
        pytest.param(1, timedelta(minutes=1), id="boundary"),
        pytest.param(5, timedelta(minutes=5), id="ordinary"),
    ],
)
def test_ttl_property_builds_timedelta(ttl_min: int, expected: timedelta) -> None:
    sut = SessionSettings(TTL_MIN=ttl_min)

    assert sut.ttl == expected


@pytest.mark.story("SEC.D4.AT.J1.A1")
def test_passwords_are_hashed_at_bcrypt_work_factor_11_by_default() -> None:
    # docs/plans/17-security.md, Step 4g. Each step up doubles the work of every guess; OWASP's
    # Password Storage Cheat Sheet asks for at least 10. Built before plan 17: no RED possible.
    sut = PasswordHasherSettings(PEPPER="p" * 32)

    assert sut.WORK_FACTOR == 11


@pytest.mark.story("SCH.D4.OP.J1.A1")
def test_search_runs_on_postgres_by_default() -> None:
    # docs/plans/11-search.md, Step 8: Postgres needs nothing beyond the database the app already
    # has, so a deployment that sets nothing gets a working search (AGENTS.md Clause 7.9).
    assert SearchSettings().BACKEND == "postgres"


@pytest.mark.story("SCH.D4.OP.J1.A1")
@pytest.mark.parametrize("backend", ["postgres", "elasticsearch"])
def test_search_accepts_each_backend(backend: str) -> None:
    assert SearchSettings.model_validate({"BACKEND": backend}).BACKEND == backend


@pytest.mark.story("SCH.D4.OP.J1.A1")
@pytest.mark.parametrize("backend", ["elastic", "Postgres", ""])
def test_search_refuses_any_other_backend(backend: str) -> None:
    # A typo can't quietly pick a backend: settings load at start-up, so the app refuses to start.
    with pytest.raises(ValidationError):
        SearchSettings.model_validate({"BACKEND": backend})


@pytest.mark.story("SCH.D4.OP.J1.A1")
def test_elasticsearch_defaults_to_the_bundled_container() -> None:
    # docs/plans/11-search.md, Step 10; Decision 17: the `elasticsearch` service, over plain HTTP
    # inside the Docker network, as its `elastic` user.
    sut = ElasticsearchSettings()

    assert sut.URL == "http://elasticsearch:9200"
    assert sut.USERNAME == "elastic"


@pytest.mark.story("SCH.D4.OP.J1.A1")
@pytest.mark.parametrize("timeout", [0, -1])
def test_elasticsearch_refuses_a_request_timeout_that_isnt_positive(timeout: float) -> None:
    # A zero or negative timeout would fail every search; refused at start-up, naming the setting.
    with pytest.raises(ValidationError):
        ElasticsearchSettings.model_validate({"REQUEST_TIMEOUT_S": timeout})
