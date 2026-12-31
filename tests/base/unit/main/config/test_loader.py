from datetime import timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.base.main.config.loader import (
    AppEnvConfig,
    CeleryEnvConfig,
    ConflictingStorageSettingsError,
    CsrfEnvConfig,
    MetricsEnvConfig,
    MissingStorageSettingsError,
    OrganizationEnvConfig,
    PasswordResetEnvConfig,
    PostgresEnvConfig,
    RateLimitEnvConfig,
    RedisEnvConfig,
    SecurityHeadersEnvConfig,
    SessionEnvConfig,
    SqlaEnvConfig,
    StorageEnvConfig,
    load_alert_settings,
    load_api_key_settings,
    load_app_settings,
    load_celery_settings,
    load_cookie_settings,
    load_csrf_settings,
    load_elasticsearch_settings,
    load_jwt_settings,
    load_metrics_settings,
    load_organization_settings,
    load_password_hasher_settings,
    load_password_reset_settings,
    load_postgres_settings,
    load_rate_limit_settings,
    load_redis_settings,
    load_search_settings,
    load_security_headers_settings,
    load_session_settings,
    load_sqla_settings,
    load_storage_settings,
)
from app.base.main.config.logging_ import LoggingLevel
from app.base.main.config.settings import PasswordResetSettings, SessionSettings


@pytest.fixture(autouse=True)
def _storage_settings_ignore_the_developers_env_file(monkeypatch: pytest.MonkeyPatch) -> None:
    # load_storage_settings reads the project's .env, which holds a developer's own storage settings,
    # real S3 ones included (docs/plans/12-file-storage.md, Step 12). The storage tests set exactly
    # what they test, so the file is left out of StorageEnvConfig for every test here.
    monkeypatch.setitem(StorageEnvConfig.model_config, "env_file", None)


@pytest.mark.parametrize(
    "logging_level",
    [
        LoggingLevel.DEBUG,
        LoggingLevel.INFO,
        LoggingLevel.WARNING,
        LoggingLevel.ERROR,
        LoggingLevel.CRITICAL,
    ],
)
def test_load_app_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch, logging_level: LoggingLevel) -> None:
    monkeypatch.setenv("APP_SERVICE_NAME", "test-service")
    monkeypatch.setenv("APP_VERSION", "test-version")
    monkeypatch.setenv("APP_ROOT_PATH", "test-path")
    monkeypatch.setenv("APP_DEBUG_MODE", "1")
    monkeypatch.setenv("APP_LOGGING_LEVEL", logging_level)

    sut = load_app_settings()

    assert sut.SERVICE_NAME == "test-service"
    assert sut.VERSION == "test-version"
    assert sut.ROOT_PATH == "test-path"
    assert sut.DEBUG_MODE is True
    assert sut.LOGGING_LEVEL == logging_level


# APP_TRUSTED_PROXIES (docs/plans/17-security.md, Step 0a): the guest list of
# reverse proxies (our own nginx, a cloud load balancer) whose X-Forwarded-For
# header the app may believe.
#
# Why it exists: behind a proxy, every connection the app sees comes from the
# proxy, so every user would look like one IP address and per-IP rate limits
# (plan 17, D1) would lump all users into one bucket. Proxies fix that by
# writing the real client's address into the X-Forwarded-For header, like a
# forwarded email naming the original sender in its body.
#
# Why it's a guest list: that header is just text, and anyone can send it. A
# client talking to the app directly could write "X-Forwarded-For: 1.2.3.4"
# and pretend to be a new address on every request, dodging the rate limits
# (threat SEC.D1.T5). So the header is only believed when the connection comes
# straight from an address on this list: the last stop before the app (for
# example nginx in the same Docker network), never "every proxy on the
# internet". A chain such as Cloudflare -> nginx -> app lists only nginx here;
# nginx itself is the one told to trust Cloudflare.
#
# The format is uvicorn's own (the same as its --forwarded-allow-ips flag),
# because uvicorn's ProxyHeadersMiddleware takes it as is: comma-separated
# addresses or address ranges. "172.18.0.0/16" is a range in CIDR notation:
# the first two numbers are fixed, so 172.18.0.0 to 172.18.255.255, which is
# how Docker writes a network's addresses.
def test_load_app_settings_reads_trusted_proxies_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    # One single proxy address and one Docker-style network range, so the test
    # shows both forms the setting accepts arriving unchanged.
    monkeypatch.setenv("APP_TRUSTED_PROXIES", "10.0.0.1,172.18.0.0/16")

    sut = load_app_settings()

    # Kept as the exact text from .env: uvicorn parses it, so the app passes
    # it on rather than inventing a second format of its own.
    assert sut.TRUSTED_PROXIES == "10.0.0.1,172.18.0.0/16"


def test_load_app_settings_trusted_proxies_defaults_to_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    # Empty means "there is no proxy in front of me, so believe nobody's
    # X-Forwarded-For header and use the connection's own address". That is
    # the safe default: it's true on a laptop and on any server where clients
    # reach the app directly, and an operator who adds a proxy must name it on
    # purpose. (An empty value makes uvicorn 0.54.0's ProxyHeadersMiddleware
    # trust no address at all.)
    #
    # Same isolation as the connect-timeout default test below: delenv clears
    # the process environment, and _env_file=None stops a developer's own .env
    # from supplying a value, so this proves the field's own default.
    monkeypatch.delenv("APP_TRUSTED_PROXIES", raising=False)

    sut = AppEnvConfig(_env_file=None)

    assert sut.TRUSTED_PROXIES == ""


def test_load_postgres_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("POSTGRES_DB", "test-db")
    monkeypatch.setenv("POSTGRES_HOST", "test-host")
    monkeypatch.setenv("POSTGRES_PORT", "123456789")
    monkeypatch.setenv("POSTGRES_USER", "test-user")
    monkeypatch.setenv("POSTGRES_PASSWORD", "test-password")

    sut = load_postgres_settings()

    assert sut.DB == "test-db"
    assert sut.HOST == "test-host"
    assert sut.PORT == 123456789
    assert sut.USER == "test-user"
    assert sut.PASSWORD == "test-password"


# A settings error stops the app at start-up, and its text goes straight into the log
# (docs/plans/17-security.md, Decision 89; AGENTS.md 5.6, "No secrets in logs").
@pytest.mark.story("SEC.D5.SY.J1.A2")
def test_a_settings_error_names_the_setting_but_never_shows_a_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    # An operator forgets POSTGRES_DB. By default pydantic's error also prints the settings it did
    # find next to the missing one, the real password included. _env_file=None keeps a developer's
    # own .env from supplying the missing name.
    monkeypatch.delenv("POSTGRES_DB", raising=False)
    monkeypatch.setenv("POSTGRES_HOST", "h")
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    monkeypatch.setenv("POSTGRES_USER", "u")
    # Short, because pydantic cuts the middle out of a long value: a long password could slip
    # past the check below half-printed.
    monkeypatch.setenv("POSTGRES_PASSWORD", "db-pw-123")

    with pytest.raises(ValidationError) as error:
        PostgresEnvConfig(_env_file=None)

    message = str(error.value)
    # Still useful: it says which setting is missing, and why that's an error.
    assert "DB\n  Field required" in message
    assert "db-pw-123" not in message


def test_load_sqla_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SQLA_ECHO", "true")
    monkeypatch.setenv("SQLA_ECHO_POOL", "true")
    monkeypatch.setenv("SQLA_POOL_SIZE", "123456789")
    monkeypatch.setenv("SQLA_MAX_OVERFLOW", "987654321")
    monkeypatch.setenv("SQLA_CONNECT_TIMEOUT_S", "123")

    sut = load_sqla_settings()

    assert sut.ECHO is True
    assert sut.ECHO_POOL is True
    assert sut.POOL_SIZE == 123456789
    assert sut.MAX_OVERFLOW == 987654321
    assert sut.CONNECT_TIMEOUT_S == 123


def test_load_sqla_settings_connect_timeout_defaults_to_5_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    # The 5 seconds main/ioc/outbound.py used to hard-code, now a setting
    # (docs/plans/15-upstream-autumn-2026.md, Step 4), so behaviour is
    # unchanged unless SQLA_CONNECT_TIMEOUT_S is set. Same isolation as the
    # invitation-TTL default test above: delenv clears the process
    # environment, and _env_file=None stops a developer's own .env from
    # supplying a value, so this proves the field default itself.
    monkeypatch.delenv("SQLA_CONNECT_TIMEOUT_S", raising=False)

    sut = SqlaEnvConfig(_env_file=None)

    assert sut.CONNECT_TIMEOUT_S == 5


def test_load_password_hasher_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PASSWORD_PEPPER", "test-pepper-test-pepper-test-pepper")
    monkeypatch.setenv("PASSWORD_WORK_FACTOR", "123456789")
    monkeypatch.setenv("PASSWORD_MAX_THREADS", "987654321")
    monkeypatch.setenv("PASSWORD_SEMAPHORE_WAIT_TIMEOUT_S", "1.23456789")

    sut = load_password_hasher_settings()

    assert sut.PEPPER == "test-pepper-test-pepper-test-pepper"
    assert sut.WORK_FACTOR == 123456789
    assert sut.MAX_THREADS == 987654321
    assert sut.SEMAPHORE_WAIT_TIMEOUT_S == 1.23456789


def test_load_jwt_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET", "test-secret-test-secret-test-secret")
    monkeypatch.setenv("JWT_ALGORITHM", "HS384")

    sut = load_jwt_settings()

    assert sut.SECRET == "test-secret-test-secret-test-secret"
    assert sut.ALGORITHM == "HS384"


def test_load_session_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SESSION_TTL_MIN", "123465789")
    monkeypatch.setenv("SESSION_REFRESH_THRESHOLD_RATIO", "0.123456789")
    # The absolute session lifetime (docs/plans/17-security.md, Step 2b; SEC.D2.AT.J1.A6).
    monkeypatch.setenv("SESSION_ABSOLUTE_TTL_MIN", "240")

    sut = load_session_settings()

    assert sut.TTL_MIN == 123465789
    assert sut.REFRESH_THRESHOLD_RATIO == 0.123456789
    assert sut.ABSOLUTE_TTL_MIN == 240
    assert sut.absolute_ttl == timedelta(minutes=240)


@pytest.mark.story("SEC.D2.AT.J1.A2")
def test_load_csrf_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    # The CSRF check's switch (docs/plans/17-security.md, Step 2c; Decision 55).
    monkeypatch.setenv("CSRF_ENABLED", "false")

    sut = load_csrf_settings()

    assert sut.ENABLED is False


@pytest.mark.story("SEC.D2.AT.J1.A2")
def test_the_csrf_check_is_on_by_default() -> None:
    # Every protection is on unless someone switches it off (Decision 55).
    assert CsrfEnvConfig(_env_file=None).ENABLED is True


@pytest.mark.story("SEC.D2.AT.J1.A6")
def test_the_absolute_session_lifetime_defaults_to_8_hours() -> None:
    # OWASP's Session Management cheat sheet: an absolute timeout of a working day, 4 to 8 hours.
    assert SessionSettings().ABSOLUTE_TTL_MIN == 480


@pytest.mark.story("SEC.D2.AT.J1.A6")
def test_the_absolute_session_lifetime_refuses_zero() -> None:
    # Zero would end every session at once: nobody could stay logged in.
    with pytest.raises(ValidationError):
        SessionSettings(ABSOLUTE_TTL_MIN=0)


@pytest.mark.story("SEC.D2.AT.J1.A6")
def test_load_session_settings_reads_the_absolute_lifetime_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    # The absolute session lifetime's switch (docs/plans/17-security.md, Decision 55). Off, a
    # session has no deadline, only the idle limit, as before Step 2b.
    monkeypatch.setenv("SESSION_ABSOLUTE_TTL_ENABLED", "false")

    sut = load_session_settings()

    assert sut.ABSOLUTE_TTL_ENABLED is False
    assert sut.absolute_ttl is None


@pytest.mark.story("SEC.D2.AT.J1.A6")
def test_the_absolute_session_lifetime_is_on_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    # Every protection is on unless someone switches it off (Decision 55). delenv and
    # _env_file=None keep a developer's own environment and .env out of it.
    monkeypatch.delenv("SESSION_ABSOLUTE_TTL_ENABLED", raising=False)

    assert SessionEnvConfig(_env_file=None).ABSOLUTE_TTL_ENABLED is True


@pytest.mark.story("SEC.D2.AT.J1.A3")
def test_load_security_headers_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    # The security headers' switch (docs/plans/17-security.md, Step 2d; Decision 55).
    monkeypatch.setenv("SECURITY_HEADERS_ENABLED", "false")

    sut = load_security_headers_settings()

    assert sut.ENABLED is False


@pytest.mark.story("SEC.D2.AT.J1.A3")
def test_the_security_headers_are_on_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SECURITY_HEADERS_ENABLED", raising=False)

    assert SecurityHeadersEnvConfig(_env_file=None).ENABLED is True


@pytest.mark.story("SEC.D3.AT.J1.A5")
def test_load_metrics_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    # The token /metrics asks for (docs/plans/17-security.md, Step 3f; Decision 65).
    monkeypatch.setenv("METRICS_TOKEN", "a-metrics-token-read-from-the-environment")

    sut = load_metrics_settings()

    assert sut.TOKEN == "a-metrics-token-read-from-the-environment"


@pytest.mark.story("SEC.D3.AT.J1.A5")
def test_metrics_has_no_token_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    # No token: /metrics stays open, so the local Prometheus reads it as before. Production refuses
    # to start without one (production_safety.py).
    monkeypatch.delenv("METRICS_TOKEN", raising=False)

    assert MetricsEnvConfig(_env_file=None).TOKEN == ""


def test_load_cookie_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COOKIE_NAME", "test-name")
    monkeypatch.setenv("COOKIE_PATH", "test-path")
    monkeypatch.setenv("COOKIE_HTTPONLY", "1")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.setenv("COOKIE_SAMESITE", "strict")

    sut = load_cookie_settings()

    assert sut.NAME == "test-name"
    assert sut.PATH == "test-path"
    assert sut.HTTPONLY is True
    assert sut.SECURE is False
    assert sut.SAMESITE == "strict"


def test_load_alert_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALERT_ENABLED", "true")
    monkeypatch.setenv("ALERT_TO_EMAILS", "oncall@example.com, backup@example.com")
    monkeypatch.setenv("ALERT_CC_EMAILS", "manager@example.com")
    monkeypatch.setenv("ALERT_BCC_EMAILS", "audit@example.com")
    monkeypatch.setenv("ALERT_COOLDOWN_S", "123.5")

    sut = load_alert_settings()

    assert sut.ENABLED is True
    assert sut.to_emails == ["oncall@example.com", "backup@example.com"]
    assert sut.cc_emails == ["manager@example.com"]
    assert sut.bcc_emails == ["audit@example.com"]
    assert sut.COOLDOWN_S == 123.5


def test_load_redis_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_HOST", "test-redis-host")
    monkeypatch.setenv("REDIS_PORT", "16379")
    monkeypatch.setenv("REDIS_DB", "2")
    monkeypatch.setenv("REDIS_RESULT_DB", "3")
    monkeypatch.setenv("REDIS_RATE_LIMIT_DB", "4")
    monkeypatch.setenv("REDIS_PASSWORD", "test-password")

    sut = load_redis_settings()

    assert sut.HOST == "test-redis-host"
    assert sut.PORT == 16379
    assert sut.DB == 2
    assert sut.RESULT_DB == 3
    assert sut.RATE_LIMIT_DB == 4
    assert sut.PASSWORD == "test-password"
    # .url/.result_url build the actual connection strings Celery needs --
    # the broker (DB) and result backend (RESULT_DB) are different Redis
    # logical databases on the same instance, so they get different URLs.
    assert sut.url == "redis://:test-password@test-redis-host:16379/2"
    assert sut.result_url == "redis://:test-password@test-redis-host:16379/3"


def test_load_redis_settings_url_omits_auth_segment_without_a_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_HOST", "redis")
    monkeypatch.setenv("REDIS_PORT", "6379")
    monkeypatch.setenv("REDIS_DB", "0")
    monkeypatch.setenv("REDIS_RESULT_DB", "1")
    monkeypatch.setenv("REDIS_PASSWORD", "")

    sut = load_redis_settings()

    # No ":@" left dangling in the URL when there's no password configured
    # (the common case for local dev, where Redis has no auth at all).
    assert sut.url == "redis://redis:6379/0"
    assert sut.result_url == "redis://redis:6379/1"


# The Redis store's box (docs/plans/17-security.md, Step 1k; Decision 46): the abuse-limit counts
# live in their own logical database on the Redis server Celery uses, so clearing one never wipes
# the other.
@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
@pytest.mark.story("SEC.D1.AT.J1.A3")
@pytest.mark.story("SEC.D1.AT.J2.A1")
@pytest.mark.story("SEC.D1.AT.J2.A4")
def test_redis_rate_limit_db_defaults_to_the_box_after_celerys(monkeypatch: pytest.MonkeyPatch) -> None:
    # Celery's queue is box 0 and its results box 1, so the counts take box 2. Same isolation as
    # the other default tests here.
    monkeypatch.delenv("REDIS_RATE_LIMIT_DB", raising=False)

    sut = RedisEnvConfig(_env_file=None)

    assert sut.RATE_LIMIT_DB == 2


@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
@pytest.mark.story("SEC.D1.AT.J1.A3")
@pytest.mark.story("SEC.D1.AT.J2.A1")
@pytest.mark.story("SEC.D1.AT.J2.A4")
def test_redis_rate_limit_db_refuses_a_negative_box(monkeypatch: pytest.MonkeyPatch) -> None:
    # Redis numbers its boxes from 0: refused at start-up, naming the setting, rather than on the
    # first login.
    monkeypatch.setenv("REDIS_RATE_LIMIT_DB", "-1")

    with pytest.raises(ValidationError, match="RATE_LIMIT_DB"):
        load_redis_settings()


def test_load_celery_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CELERY_ENABLED", "false")
    monkeypatch.setenv("CELERY_TASK_DEFAULT_QUEUE", "test-queue")
    monkeypatch.setenv("CELERY_TASK_ACKS_LATE", "false")
    monkeypatch.setenv("CELERY_WORKER_PREFETCH_MULTIPLIER", "7")
    monkeypatch.setenv("CELERY_WORKER_CONCURRENCY", "3")

    sut = load_celery_settings()

    assert sut.ENABLED is False
    assert sut.TASK_DEFAULT_QUEUE == "test-queue"
    assert sut.TASK_ACKS_LATE is False
    assert sut.WORKER_CONCURRENCY == 3
    assert sut.WORKER_PREFETCH_MULTIPLIER == 7


def test_load_api_key_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_KEY_MAX_PER_USER", "7")

    sut = load_api_key_settings()

    assert sut.MAX_PER_USER == 7


@pytest.mark.story("SCH.D4.OP.J1.A1")
def test_load_search_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    # The value that isn't the default, so a default can't pass by accident
    # (docs/plans/11-search.md, Step 8).
    monkeypatch.setenv("SEARCH_BACKEND", "elasticsearch")

    sut = load_search_settings()

    assert sut.BACKEND == "elasticsearch"


@pytest.mark.story("SCH.D4.OP.J1.A1")
def test_load_elasticsearch_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    # Unusual values, so a default can't pass by accident (docs/plans/11-search.md, Step 10). The
    # password is the same variable the bundled container reads, so one value sets both sides.
    monkeypatch.setenv("ELASTICSEARCH_URL", "https://search.example.com:9243")
    monkeypatch.setenv("ELASTICSEARCH_USERNAME", "search_app")
    monkeypatch.setenv("ELASTICSEARCH_PASSWORD", "notthedefault42")
    monkeypatch.setenv("ELASTICSEARCH_REQUEST_TIMEOUT_S", "2.5")

    sut = load_elasticsearch_settings()

    assert sut.URL == "https://search.example.com:9243"
    assert sut.USERNAME == "search_app"
    assert sut.PASSWORD == "notthedefault42"
    assert sut.REQUEST_TIMEOUT_S == 2.5


# The abuse limits (docs/plans/17-security.md, Step 1d; Decision 33): one block of RATE_LIMIT_
# settings in .env, so an operator can, for example, raise the per-IP login limit for a large
# office behind one address without touching code.
@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
@pytest.mark.story("SEC.D1.AT.J1.A3")
@pytest.mark.story("SEC.D1.AT.J2.A1")
@pytest.mark.story("SEC.D1.AT.J2.A2")
@pytest.mark.story("SEC.D1.AT.J2.A3")
@pytest.mark.story("SEC.D1.AT.J2.A4")
def test_load_rate_limit_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    # Unusual numbers, so a default can't pass by accident.
    monkeypatch.setenv("RATE_LIMIT_LOGIN_PER_USERNAME", "7")
    monkeypatch.setenv("RATE_LIMIT_LOGIN_PER_IP", "21")
    monkeypatch.setenv("RATE_LIMIT_LOGIN_WINDOW_S", "600")
    monkeypatch.setenv("RATE_LIMIT_IPV6_PREFIX_LENGTH", "56")
    monkeypatch.setenv("RATE_LIMIT_SIGNUP_PER_IP", "4")
    monkeypatch.setenv("RATE_LIMIT_SIGNUP_WINDOW_S", "7200")
    monkeypatch.setenv("RATE_LIMIT_REQUESTS_PER_IP_PER_MINUTE", "123")
    monkeypatch.setenv("RATE_LIMIT_REQUESTS_PER_IP_PER_HOUR", "4321")
    monkeypatch.setenv("RATE_LIMIT_REQUESTS_PER_KEY_PER_MINUTE", "234")
    monkeypatch.setenv("RATE_LIMIT_REQUESTS_PER_KEY_PER_HOUR", "5432")
    monkeypatch.setenv("RATE_LIMIT_MAX_BODY_BYTES", "65536")
    monkeypatch.setenv("RATE_LIMIT_MAX_REQUESTS_IN_FLIGHT", "37")
    monkeypatch.setenv("RATE_LIMIT_STORE", "redis")
    monkeypatch.setenv("RATE_LIMIT_REDIS_TIMEOUT_SECONDS", "2.5")

    sut = load_rate_limit_settings()

    assert sut.LOGIN_PER_USERNAME == 7
    assert sut.LOGIN_PER_IP == 21
    assert sut.LOGIN_WINDOW_S == 600
    assert sut.IPV6_PREFIX_LENGTH == 56
    assert sut.SIGNUP_PER_IP == 4
    assert sut.SIGNUP_WINDOW_S == 7200
    assert sut.REQUESTS_PER_IP_PER_MINUTE == 123
    assert sut.REQUESTS_PER_IP_PER_HOUR == 4321
    assert sut.REQUESTS_PER_KEY_PER_MINUTE == 234
    assert sut.REQUESTS_PER_KEY_PER_HOUR == 5432
    assert sut.MAX_BODY_BYTES == 65536
    assert sut.MAX_REQUESTS_IN_FLIGHT == 37
    assert sut.STORE == "redis"
    assert sut.REDIS_TIMEOUT_SECONDS == 2.5


@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
@pytest.mark.story("SEC.D1.AT.J1.A3")
@pytest.mark.story("SEC.D1.AT.J2.A1")
@pytest.mark.story("SEC.D1.AT.J2.A2")
@pytest.mark.story("SEC.D1.AT.J2.A3")
@pytest.mark.story("SEC.D1.AT.J2.A4")
def test_rate_limit_settings_default_to_the_plans_values(monkeypatch: pytest.MonkeyPatch) -> None:
    # The plan's defaults (D1 "Defaults"): 10 failed logins per username and 30 per IP address
    # (three times as many, for an office behind one address) in 15 minutes, IPv6 counted by /64
    # blocks, and 10 sign-ups per IP address an hour (OWASP's example is 3; 10 allows an office
    # behind one address), and 300 requests a minute and 5000 an hour per IP address and per API
    # key (Step 1g), request bodies up to 1 MiB (Step 1h), 100 requests in flight per process
    # (Step 1i), and the counts kept in Postgres, with a 1-second Redis timeout for when the Redis
    # store is chosen (Step 1k; Decisions 50 and 51). Same isolation as the other default tests
    # here: delenv clears the process environment, and _env_file=None stops a developer's own .env
    # from supplying a value.
    for name in (
        "LOGIN_PER_USERNAME",
        "LOGIN_PER_IP",
        "LOGIN_WINDOW_S",
        "IPV6_PREFIX_LENGTH",
        "SIGNUP_PER_IP",
        "SIGNUP_WINDOW_S",
        "REQUESTS_PER_IP_PER_MINUTE",
        "REQUESTS_PER_IP_PER_HOUR",
        "REQUESTS_PER_KEY_PER_MINUTE",
        "REQUESTS_PER_KEY_PER_HOUR",
        "MAX_BODY_BYTES",
        "MAX_REQUESTS_IN_FLIGHT",
        "STORE",
        "REDIS_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(f"RATE_LIMIT_{name}", raising=False)

    sut = RateLimitEnvConfig(_env_file=None)

    assert sut.LOGIN_PER_USERNAME == 10
    assert sut.LOGIN_PER_IP == 30
    assert sut.LOGIN_WINDOW_S == 900
    assert sut.IPV6_PREFIX_LENGTH == 64
    assert sut.SIGNUP_PER_IP == 10
    assert sut.SIGNUP_WINDOW_S == 3600
    assert sut.REQUESTS_PER_IP_PER_MINUTE == 300
    assert sut.REQUESTS_PER_IP_PER_HOUR == 5000
    assert sut.REQUESTS_PER_KEY_PER_MINUTE == 300
    assert sut.REQUESTS_PER_KEY_PER_HOUR == 5000
    assert sut.MAX_BODY_BYTES == 1_048_576  # 1 MiB
    assert sut.MAX_REQUESTS_IN_FLIGHT == 100
    assert sut.STORE == "postgres"
    assert sut.REDIS_TIMEOUT_SECONDS == 1
    # The windows as durations, which is what a RateLimitRule takes, like SessionSettings.ttl.
    assert sut.login_window == timedelta(minutes=15)
    assert sut.signup_window == timedelta(hours=1)


# The abuse limits' switches (docs/plans/17-security.md, Decision 55), each next to its limit's
# numbers under RATE_LIMIT_, ending in _ENABLED like CSRF_ENABLED.
_RATE_LIMIT_SWITCHES = ("LOGIN", "SIGNUP", "REQUESTS", "BODY_SIZE", "OVERLOAD_GUARD")


@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
@pytest.mark.story("SEC.D1.AT.J1.A3")
@pytest.mark.story("SEC.D1.AT.J2.A1")
@pytest.mark.story("SEC.D1.AT.J2.A2")
@pytest.mark.story("SEC.D1.AT.J2.A3")
@pytest.mark.story("SEC.D1.AT.J2.A4")
def test_load_rate_limit_settings_reads_the_switches(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _RATE_LIMIT_SWITCHES:
        monkeypatch.setenv(f"RATE_LIMIT_{name}_ENABLED", "false")

    sut = load_rate_limit_settings()

    assert sut.LOGIN_ENABLED is False
    assert sut.SIGNUP_ENABLED is False
    assert sut.REQUESTS_ENABLED is False
    assert sut.BODY_SIZE_ENABLED is False
    assert sut.OVERLOAD_GUARD_ENABLED is False


@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
@pytest.mark.story("SEC.D1.AT.J1.A3")
@pytest.mark.story("SEC.D1.AT.J2.A1")
@pytest.mark.story("SEC.D1.AT.J2.A2")
@pytest.mark.story("SEC.D1.AT.J2.A3")
@pytest.mark.story("SEC.D1.AT.J2.A4")
def test_every_abuse_limit_is_on_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    # Every protection is on unless someone switches it off (Decision 55).
    for name in _RATE_LIMIT_SWITCHES:
        monkeypatch.delenv(f"RATE_LIMIT_{name}_ENABLED", raising=False)

    sut = RateLimitEnvConfig(_env_file=None)

    assert sut.LOGIN_ENABLED is True
    assert sut.SIGNUP_ENABLED is True
    assert sut.REQUESTS_ENABLED is True
    assert sut.BODY_SIZE_ENABLED is True
    assert sut.OVERLOAD_GUARD_ENABLED is True


@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
@pytest.mark.story("SEC.D1.AT.J1.A3")
@pytest.mark.story("SEC.D1.AT.J2.A1")
@pytest.mark.story("SEC.D1.AT.J2.A2")
@pytest.mark.story("SEC.D1.AT.J2.A3")
@pytest.mark.story("SEC.D1.AT.J2.A4")
@pytest.mark.parametrize(
    ("name", "value"),
    [
        # A limit of 0 would refuse every login, sign-up or request, and a window of 0 can't hold a count.
        ("LOGIN_PER_USERNAME", "0"),
        ("LOGIN_PER_IP", "0"),
        ("LOGIN_WINDOW_S", "0"),
        ("SIGNUP_PER_IP", "0"),
        ("SIGNUP_WINDOW_S", "0"),
        ("REQUESTS_PER_IP_PER_MINUTE", "0"),
        ("REQUESTS_PER_IP_PER_HOUR", "0"),
        ("REQUESTS_PER_KEY_PER_MINUTE", "0"),
        ("REQUESTS_PER_KEY_PER_HOUR", "0"),
        # A body limit of 0 would refuse every request that sends a body.
        ("MAX_BODY_BYTES", "0"),
        # A limit of 0 requests in flight would answer every request with 503.
        ("MAX_REQUESTS_IN_FLIGHT", "0"),
        # An IPv6 address has 128 bits, so a prefix must be between 1 and 128.
        ("IPV6_PREFIX_LENGTH", "0"),
        ("IPV6_PREFIX_LENGTH", "129"),
        # Only the two stores there are; a typo like "reddis" mustn't quietly fall back to one.
        ("STORE", "memcached"),
        # A timeout of 0 would refuse every Redis command before it could be answered.
        ("REDIS_TIMEOUT_SECONDS", "0"),
    ],
)
def test_rate_limit_settings_refuse_values_that_make_no_sense(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    # Refused at start-up, naming the setting, rather than discovered when the first login fails.
    monkeypatch.setenv(f"RATE_LIMIT_{name}", value)

    with pytest.raises(ValidationError, match=name):
        load_rate_limit_settings()


def test_load_organization_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    # How long a pending organization invitation stays acceptable -- read by
    # InviteOrganizationMember to set each invitation's expires_at.
    monkeypatch.setenv("ORGANIZATION_INVITATION_TTL_DAYS", "3")

    sut = load_organization_settings()

    assert sut.INVITATION_TTL_DAYS == 3


def test_load_organization_settings_invitation_ttl_defaults_to_7_days(monkeypatch: pytest.MonkeyPatch) -> None:
    # The documented default (docs/plans/9-organizations.md) when a deployment
    # never sets the variable. Same isolation as the CELERY_ENABLED default
    # test below: delenv clears the process environment, and _env_file=None
    # stops a developer's own .env from supplying a value, so this proves the
    # field default itself.
    monkeypatch.delenv("ORGANIZATION_INVITATION_TTL_DAYS", raising=False)

    sut = OrganizationEnvConfig(_env_file=None)

    assert sut.INVITATION_TTL_DAYS == 7


def test_load_celery_settings_enabled_defaults_to_true(monkeypatch: pytest.MonkeyPatch) -> None:
    # A deployment that never sets CELERY_ENABLED at all (the common case)
    # should default to Celery being on -- disabling it is an opt-in choice
    # for a Celery-less deployment, not the default. monkeypatch.delenv only
    # clears the process environment; load_celery_settings() (via
    # CeleryEnvConfig's env_file=.env) would still pick up an explicit
    # CELERY_ENABLED from .env itself if one is set (e.g. a developer's own
    # .secrets override) -- _env_file=None here removes that second source
    # too, so this only proves the field default, not today's local config.
    monkeypatch.delenv("CELERY_ENABLED", raising=False)

    sut = CeleryEnvConfig(_env_file=None)

    assert sut.ENABLED is True


# The password reset (docs/plans/17-security.md, Step 4b): how long a reset link works, and the
# address of the page the link opens.
@pytest.mark.story("SEC.D4.US.J1.A1")
def test_load_password_reset_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    # Unusual values, so a default can't pass by accident.
    monkeypatch.setenv("PASSWORD_RESET_TOKEN_LIFETIME_MIN", "45")
    monkeypatch.setenv("PASSWORD_RESET_LINK_URL", "https://app.example.com/account/reset")

    sut = load_password_reset_settings()

    assert sut.TOKEN_LIFETIME_MIN == 45
    assert sut.LINK_URL == "https://app.example.com/account/reset"
    assert sut.token_lifetime == timedelta(minutes=45)


@pytest.mark.story("SEC.D4.US.J1.A1")
def test_a_reset_link_works_for_30_minutes_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    # OWASP's Forgot Password cheat sheet asks for a short lifetime; 30 minutes is the story's default.
    monkeypatch.delenv("PASSWORD_RESET_TOKEN_LIFETIME_MIN", raising=False)

    assert PasswordResetEnvConfig(_env_file=None).TOKEN_LIFETIME_MIN == 30


@pytest.mark.story("SEC.D4.US.J1.A1")
@pytest.mark.parametrize("minutes", [0, 1441])
def test_a_reset_links_lifetime_refuses_zero_and_more_than_a_day(minutes: int) -> None:
    # Zero would make every link expire as it's sent; more than 24 hours is past the NIST limit for
    # emailed codes (SP 800-63B), which the story caps it at.
    with pytest.raises(ValidationError):
        PasswordResetSettings(TOKEN_LIFETIME_MIN=minutes)


@pytest.mark.story("SEC.D4.US.J1.A1")
def test_a_reset_links_lifetime_accepts_exactly_a_day() -> None:
    assert PasswordResetSettings(TOKEN_LIFETIME_MIN=1440).token_lifetime == timedelta(hours=24)


# File storage (docs/plans/12-file-storage.md, Step 4): where files live. The size and count limits
# join these settings with the steps whose use cases read them (Steps 6 to 8), and the S3 ones with
# the S3 adapter (Step 11).
@pytest.mark.story("FIL.D7.OP.J1.A1")
def test_load_storage_settings_reads_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    # An unusual folder, so the default can't pass by accident. "local" is the only backend until
    # the S3 adapter arrives.
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("STORAGE_LOCAL_ROOT", "/srv/app-files")

    sut = load_storage_settings()

    assert sut.BACKEND == "local"
    assert sut.LOCAL_ROOT == Path("/srv/app-files")


@pytest.mark.story("FIL.D7.OP.J1.A1")
def test_files_are_kept_on_the_servers_disk_under_var_storage_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    # The smallest viable default (AGENTS.md Clause 6.7): a folder in the project, needing nothing but
    # the app. A relative path, so it lands in /code/var/storage in the containers and in the project
    # folder when the app runs on the computer. _env_file=None, so a developer's .env can't supply it.
    monkeypatch.delenv("STORAGE_BACKEND", raising=False)
    monkeypatch.delenv("STORAGE_LOCAL_ROOT", raising=False)

    sut = StorageEnvConfig(_env_file=None)

    assert sut.BACKEND == "local"
    assert sut.LOCAL_ROOT == Path("var/storage")


# A user's documents (docs/plans/12-file-storage.md, Step 6; Decision 6): how large one may be, and
# how many one user may hold. UploadMyDocument's own tests use plain values; these prove the
# variables reach it.
@pytest.mark.story("FIL.D3.US.J2.A1")
def test_load_storage_settings_reads_the_document_limits_from_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    # Unusual values, so a default can't pass by accident.
    monkeypatch.setenv("STORAGE_DOCUMENT_MAX_BYTES", "2097152")
    monkeypatch.setenv("STORAGE_DOCUMENTS_MAX", "3")

    sut = load_storage_settings()

    assert sut.DOCUMENT_MAX_BYTES == 2097152
    assert sut.DOCUMENTS_MAX == 3


@pytest.mark.story("FIL.D3.US.J2.A1")
def test_a_document_may_be_10_mib_and_a_user_may_hold_10_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STORAGE_DOCUMENT_MAX_BYTES", raising=False)
    monkeypatch.delenv("STORAGE_DOCUMENTS_MAX", raising=False)

    sut = StorageEnvConfig(_env_file=None)

    assert sut.DOCUMENT_MAX_BYTES == 10 * 1024 * 1024
    assert sut.DOCUMENTS_MAX == 10


# A user's picture (docs/plans/12-file-storage.md, Step 7; Decision 6): how large it may be.
# UploadMyImage's own tests use a plain value; these prove the variable reaches it.
@pytest.mark.story("FIL.D1.US.J1.A1")
def test_load_storage_settings_reads_the_image_limit_from_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STORAGE_IMAGE_MAX_BYTES", "1048576")

    assert load_storage_settings().IMAGE_MAX_BYTES == 1048576


@pytest.mark.story("FIL.D1.US.J1.A1")
def test_an_image_may_be_5_mib_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("STORAGE_IMAGE_MAX_BYTES", raising=False)

    assert StorageEnvConfig(_env_file=None).IMAGE_MAX_BYTES == 5 * 1024 * 1024


# An organization's images (docs/plans/12-file-storage.md, Step 8; Decisions 5 and 37): how many it
# may hold, Organizations' own rule, so one of its settings. UploadOrganizationImage's own tests use a
# plain value; these prove the variable reaches it.
@pytest.mark.story("FIL.D2.OM.J1.A1")
def test_load_organization_settings_reads_the_images_limit_from_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORGANIZATION_IMAGES_MAX", "4")

    assert load_organization_settings().IMAGES_MAX == 4


@pytest.mark.story("FIL.D2.OM.J1.A1")
def test_an_organization_may_hold_10_images_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ORGANIZATION_IMAGES_MAX", raising=False)

    assert OrganizationEnvConfig(_env_file=None).IMAGES_MAX == 10


@pytest.mark.story("FIL.D7.OP.J1.A1")
@pytest.mark.parametrize("backend", ["ftp", "s3"])
def test_an_unknown_storage_backend_stops_start_up(monkeypatch: pytest.MonkeyPatch, backend: str) -> None:
    # A typo must never quietly pick a backend, as SEARCH_BACKEND and RATE_LIMIT_STORE refuse one.
    # "s3" too: the provider is named instead (docs/plans/12-file-storage.md, Decision 41).
    monkeypatch.setenv("STORAGE_BACKEND", backend)

    with pytest.raises(ValidationError, match="BACKEND"):
        load_storage_settings()


# AWS S3 and Cloudflare R2 (docs/plans/12-file-storage.md, Step 11; Decisions 10, 11, 15 and 16):
# one adapter, told apart only by these settings. The adapter's own tests use plain values; these
# prove the variables reach it.
_S3_VARIABLES = (
    "STORAGE_S3_ENDPOINT_URL",
    "STORAGE_S3_REGION",
    "STORAGE_S3_PUBLIC_BUCKET",
    "STORAGE_S3_PRIVATE_BUCKET",
    "STORAGE_S3_PUBLIC_BASE_URL",
    "STORAGE_S3_ACCESS_KEY_ID",
    "STORAGE_S3_SECRET_ACCESS_KEY",
    "STORAGE_SIGNED_URL_TTL_S",
)


@pytest.mark.story("FIL.D7.OP.J1.A1")
def test_load_storage_settings_reads_the_s3_settings_from_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    # Cloudflare R2's shape (its boto3 page): an account endpoint and the region "auto". Unusual
    # values, so a default can't pass by accident.
    monkeypatch.setenv("STORAGE_BACKEND", "r2")
    monkeypatch.setenv("STORAGE_S3_ENDPOINT_URL", "https://abc123.r2.cloudflarestorage.com")
    monkeypatch.setenv("STORAGE_S3_REGION", "auto")
    monkeypatch.setenv("STORAGE_S3_PUBLIC_BUCKET", "example-public")
    monkeypatch.setenv("STORAGE_S3_PRIVATE_BUCKET", "example-private")
    monkeypatch.setenv("STORAGE_S3_PUBLIC_BASE_URL", "https://files.example.com")
    monkeypatch.setenv("STORAGE_S3_ACCESS_KEY_ID", "example-key-id")
    monkeypatch.setenv("STORAGE_S3_SECRET_ACCESS_KEY", "example-secret")
    monkeypatch.setenv("STORAGE_SIGNED_URL_TTL_S", "90")

    sut = load_storage_settings()

    assert sut.BACKEND == "r2"
    assert (sut.S3_ENDPOINT_URL, sut.S3_REGION) == ("https://abc123.r2.cloudflarestorage.com", "auto")
    assert (sut.S3_PUBLIC_BUCKET, sut.S3_PRIVATE_BUCKET) == ("example-public", "example-private")
    assert sut.S3_PUBLIC_BASE_URL == "https://files.example.com"
    assert (sut.S3_ACCESS_KEY_ID, sut.S3_SECRET_ACCESS_KEY) == ("example-key-id", "example-secret")
    assert sut.SIGNED_URL_TTL_S == 90


@pytest.mark.story("FIL.D7.OP.J1.A1")
def test_a_download_link_lasts_60_seconds_and_there_is_no_endpoint_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 60 seconds, as Zulip's SIGNED_UPLOAD_URL_DURATION (Decision 16). No endpoint, which is what
    # STORAGE_BACKEND=aws takes (Decision 41); us-east-1 is a real AWS region.
    for name in _S3_VARIABLES:
        monkeypatch.delenv(name, raising=False)

    sut = StorageEnvConfig(_env_file=None)

    assert sut.SIGNED_URL_TTL_S == 60
    assert (sut.S3_ENDPOINT_URL, sut.S3_REGION) == ("", "us-east-1")


@pytest.mark.story("FIL.D7.OP.J1.A1")
def test_s3_without_its_buckets_keys_or_public_address_stops_start_up_naming_them_never_their_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Plan 17's rule for start-up refusals (Decision 89): name what's wrong, never a value, since
    # the secret key is among them (AGENTS.md Clause 11.2).
    for name in _S3_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("STORAGE_BACKEND", "aws")
    monkeypatch.setenv("STORAGE_S3_PUBLIC_BUCKET", "example-public")
    monkeypatch.setenv("STORAGE_S3_SECRET_ACCESS_KEY", "do-not-print-this-secret")

    with pytest.raises(MissingStorageSettingsError) as refused:
        load_storage_settings()

    message = str(refused.value)
    assert "STORAGE_BACKEND=aws" in message
    for missing in ("STORAGE_S3_PRIVATE_BUCKET", "STORAGE_S3_PUBLIC_BASE_URL", "STORAGE_S3_ACCESS_KEY_ID"):
        assert missing in message
    for given in ("STORAGE_S3_PUBLIC_BUCKET", "STORAGE_S3_SECRET_ACCESS_KEY"):
        assert given not in message
    assert "do-not-print-this-secret" not in message
    assert "example-public" not in message


def _complete_s3_settings(monkeypatch: pytest.MonkeyPatch, backend: str) -> None:
    # Every setting the adapter needs except the endpoint, which the tests below set or leave out.
    for name in _S3_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("STORAGE_BACKEND", backend)
    monkeypatch.setenv("STORAGE_S3_PUBLIC_BUCKET", "example-public")
    monkeypatch.setenv("STORAGE_S3_PRIVATE_BUCKET", "example-private")
    monkeypatch.setenv("STORAGE_S3_PUBLIC_BASE_URL", "https://files.example.com")
    monkeypatch.setenv("STORAGE_S3_ACCESS_KEY_ID", "example-key-id")
    monkeypatch.setenv("STORAGE_S3_SECRET_ACCESS_KEY", "example-secret")


@pytest.mark.story("FIL.D7.OP.J1.A1")
@pytest.mark.parametrize("backend", ["r2", "s3-compatible"])
def test_r2_or_another_s3_compatible_service_without_its_endpoint_stops_start_up(
    monkeypatch: pytest.MonkeyPatch, backend: str
) -> None:
    # Without an endpoint boto3 would send these keys to AWS (Decision 41), a confusing failure at the
    # first upload; refused at start-up instead, naming the setting.
    _complete_s3_settings(monkeypatch, backend)

    with pytest.raises(MissingStorageSettingsError) as refused:
        load_storage_settings()

    assert f"STORAGE_BACKEND={backend}" in str(refused.value)
    assert "STORAGE_S3_ENDPOINT_URL" in str(refused.value)


@pytest.mark.story("FIL.D7.OP.J1.A1")
def test_aws_with_an_endpoint_stops_start_up(monkeypatch: pytest.MonkeyPatch) -> None:
    # An endpoint left over from R2 would send AWS keys to Cloudflare (Decision 41). The message names
    # the setting, never its value.
    _complete_s3_settings(monkeypatch, "aws")
    monkeypatch.setenv("STORAGE_S3_ENDPOINT_URL", "https://abc123.r2.cloudflarestorage.com")

    with pytest.raises(ConflictingStorageSettingsError) as refused:
        load_storage_settings()

    message = str(refused.value)
    assert "STORAGE_BACKEND=aws" in message
    assert "STORAGE_S3_ENDPOINT_URL" in message
    assert "abc123" not in message
