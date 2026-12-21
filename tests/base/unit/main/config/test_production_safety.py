"""
The production safety check (docs/plans/17-security.md, Step 0b; Decision 2).

Some settings are fine on a laptop but dangerous on a real server: a session cookie that travels
over plain HTTP, tracebacks shown to anyone, or the REPLACE_THIS_WITH_... secrets from
env.example that every copy of this template shares. With ENVIRONMENT=production the app refuses
to start when any of them is set, and names every one it found, so an operator fixes them all in
one go. It's the same idea as the existing rule that refuses a JWT_SECRET under 32 characters:
like a car that won't start with the handbrake on. Development is never blocked.

Deliberately NOT checked (plan 17, Decision 20), so nobody adds them without knowing the trade-off:
an empty REDIS_PASSWORD (giving Redis a password needs a Docker change the human maintainer
deferred, Decision 13, so refusing it would stop every production deployment that uses Celery);
APP_LOGGING_LEVEL=DEBUG (noisier logs, not a danger on its own); and COOKIE_SAMESITE=none (plan
18's frontend may legitimately need it).
"""

from typing import Literal

import pytest

from app.base.main.config import production_safety
from app.base.main.config.production_safety import (
    UnsafeProductionSettingsError,
    check_production_safety,
    check_production_safety_from_environment,
)
from app.base.main.config.settings import (
    AppSettings,
    CookieSettings,
    CsrfSettings,
    JwtSettings,
    MetricsSettings,
    PasswordHasherSettings,
    PostgresSettings,
    RateLimitSettings,
    SecurityHeadersSettings,
    SessionSettings,
    SqlaSettings,
)
from app.shared.main.config.settings import EmailSettings

# Values that are safe in production: real-looking secrets of 32 characters or more, nothing like
# the env.example placeholders.
SAFE_JWT_SECRET = "a-real-jwt-secret-of-at-least-32-characters-0001"
SAFE_PEPPER = "a-real-pepper-value-of-at-least-32-characters-0002"

# The exact placeholders env.example ships today. Anyone who has read this public repository knows
# them, so a deployment still using them is as good as having no secret at all.
PLACEHOLDER_JWT_SECRET = "REPLACE_THIS_WITH_YOUR_OWN_SECRET_JWT_SECRET_VALUE"
PLACEHOLDER_PEPPER = "REPLACE_THIS_WITH_YOUR_OWN_SECRET_PEPPER_VALUE"

# The database password env.example ships. Fine for a local Postgres on a laptop; on a real server
# it's the first password anyone would try.
SAFE_DB_PASSWORD = "a-real-database-password-0003"
EXAMPLE_DB_PASSWORD = "password"

# The token Prometheus sends to read /metrics (Decision 65), as long as the other secrets.
SAFE_METRICS_TOKEN = "a-real-metrics-token-of-at-least-32-characters-0004"


def _check(
    *,
    environment: Literal["development", "production"] = "production",
    debug_mode: bool = False,
    cookie_secure: bool = True,
    cookie_httponly: bool = True,
    cookie_path: str = "/",
    csrf_enabled: bool = True,
    jwt_secret: str = SAFE_JWT_SECRET,
    pepper: str = SAFE_PEPPER,
    db_password: str = SAFE_DB_PASSWORD,
    email_use_console: bool = False,
    sqla_echo: bool = False,
    # The protections' switches (Decision 55): every one on, unless the test switches one off.
    rate_limit_settings: RateLimitSettings | None = None,
    session_settings: SessionSettings | None = None,
    security_headers_settings: SecurityHeadersSettings | None = None,
    # The token /metrics asks for (Decision 65): a real one, unless the test says otherwise.
    metrics_token: str = SAFE_METRICS_TOKEN,
) -> None:
    """
    Runs the check with safe production settings, except for whatever the test overrides, so each
    test changes exactly the one thing it is about.
    """
    check_production_safety(
        app_settings=AppSettings(ENVIRONMENT=environment, DEBUG_MODE=debug_mode),
        cookie_settings=CookieSettings(SECURE=cookie_secure, HTTPONLY=cookie_httponly, PATH=cookie_path),
        csrf_settings=CsrfSettings(ENABLED=csrf_enabled),
        jwt_settings=JwtSettings(SECRET=jwt_secret),
        password_hasher_settings=PasswordHasherSettings(PEPPER=pepper),
        postgres_settings=PostgresSettings(DB="app", HOST="db", PORT=5432, USER="app", PASSWORD=db_password),
        email_settings=EmailSettings(USE_CONSOLE=email_use_console),
        sqla_settings=SqlaSettings(ECHO=sqla_echo),
        rate_limit_settings=rate_limit_settings or RateLimitSettings(),
        session_settings=session_settings or SessionSettings(),
        security_headers_settings=security_headers_settings or SecurityHeadersSettings(),
        metrics_settings=MetricsSettings(TOKEN=metrics_token),
    )


@pytest.mark.story("SEC.D2.AT.J1.A1")
@pytest.mark.story("SEC.D2.AT.J1.A4")
@pytest.mark.story("SEC.D3.AT.J1.A1")
@pytest.mark.story("SEC.D7.OP.J1.A3")
@pytest.mark.story("SEC.D5.SY.J1.A2")
def test_development_is_never_blocked_even_with_every_unsafe_value() -> None:
    # A laptop runs over plain HTTP, wants tracebacks and SQL in the log while debugging, prints
    # emails instead of sending them, and uses env.example's placeholders and database password
    # until someone changes them. None of that is a risk there, so the template keeps working out
    # of the box.
    _check(
        environment="development",
        debug_mode=True,
        cookie_secure=False,
        cookie_httponly=False,
        cookie_path="/api",
        csrf_enabled=False,
        jwt_secret=PLACEHOLDER_JWT_SECRET,
        pepper=PLACEHOLDER_PEPPER,
        db_password=EXAMPLE_DB_PASSWORD,
        email_use_console=True,
        sqla_echo=True,
        # Every protection switched off (Decision 55): what the switches are for, on a laptop.
        rate_limit_settings=RateLimitSettings(
            LOGIN_ENABLED=False,
            SIGNUP_ENABLED=False,
            REQUESTS_ENABLED=False,
            BODY_SIZE_ENABLED=False,
            OVERLOAD_GUARD_ENABLED=False,
        ),
        session_settings=SessionSettings(ABSOLUTE_TTL_ENABLED=False),
        security_headers_settings=SecurityHeadersSettings(ENABLED=False),
        # No metrics token: /metrics is open, for the local Prometheus (Decision 65).
        metrics_token="",
    )


# Every loader the check uses besides load_app_settings, which says which environment this is.
_LOADERS_ONLY_PRODUCTION_NEEDS = (
    "load_cookie_settings",
    "load_csrf_settings",
    "load_jwt_settings",
    "load_password_hasher_settings",
    "load_postgres_settings",
    "load_email_settings",
    "load_sqla_settings",
    "load_rate_limit_settings",
    "load_session_settings",
    "load_security_headers_settings",
    "load_metrics_settings",
)


@pytest.mark.story("SEC.D7.OP.J1.A3")
def test_development_loads_no_setting_beyond_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    # The worker runs this check as its file is imported, and so does every tool that imports the
    # whole app, such as slotscheck in make check. A fresh clone and GitHub's CI have no .env, so a
    # setting with no default (JWT_SECRET) can't load there. In development the check has nothing to
    # check, so it must stop after reading ENVIRONMENT and load nothing else.
    monkeypatch.setenv("ENVIRONMENT", "development")

    def _must_not_load() -> None:
        raise AssertionError("development must not load this setting")

    for name in _LOADERS_ONLY_PRODUCTION_NEEDS:
        monkeypatch.setattr(production_safety, name, _must_not_load)

    check_production_safety_from_environment()


@pytest.mark.story("SEC.D2.AT.J1.A1")
@pytest.mark.story("SEC.D2.AT.J1.A4")
@pytest.mark.story("SEC.D3.AT.J1.A1")
@pytest.mark.story("SEC.D7.OP.J1.A3")
@pytest.mark.story("SEC.D5.SY.J1.A2")
def test_production_with_safe_settings_starts() -> None:
    # The check must never stand in the way of a correctly configured server.
    _check()


@pytest.mark.story("SEC.D2.AT.J1.A1")
def test_production_refuses_a_session_cookie_sent_over_plain_http() -> None:
    # COOKIE_SECURE=false lets the browser send the session cookie over plain HTTP, where anyone on
    # the same network (a café's Wi-Fi, say) can read it and act as the user.
    with pytest.raises(UnsafeProductionSettingsError, match="COOKIE_SECURE"):
        _check(cookie_secure=False)


@pytest.mark.story("SEC.D2.AT.J1.A1")
def test_production_refuses_a_session_cookie_path_other_than_the_root() -> None:
    # In production the cookie is named __Host-... (Decision 52), and a browser accepts a __Host-
    # cookie only with Path=/. With any other path the browser would drop the cookie, and nobody
    # could stay logged in, so the app refuses to start and says why instead.
    with pytest.raises(UnsafeProductionSettingsError, match="COOKIE_PATH"):
        _check(cookie_path="/api")


@pytest.mark.story("SEC.D2.AT.J1.A2")
def test_production_refuses_the_csrf_check_switched_off() -> None:
    # CSRF_ENABLED=false exists to compare the app's behaviour with and without the check on a
    # laptop (Decision 55). Left off on a real server, any site a logged-in user visits could
    # change their account.
    with pytest.raises(UnsafeProductionSettingsError, match="CSRF_ENABLED"):
        _check(csrf_enabled=False)


# Every other protection's switch (Decision 55) is refused off in production in the same way: each
# exists to compare the app with and without its protection on a laptop, never to run without it.


@pytest.mark.story("SEC.D1.AT.J1.A1")
@pytest.mark.story("SEC.D1.AT.J1.A2")
def test_production_refuses_the_login_limits_switched_off() -> None:
    with pytest.raises(UnsafeProductionSettingsError, match="RATE_LIMIT_LOGIN_ENABLED"):
        _check(rate_limit_settings=RateLimitSettings(LOGIN_ENABLED=False))


@pytest.mark.story("SEC.D1.AT.J1.A3")
def test_production_refuses_the_sign_up_limit_switched_off() -> None:
    with pytest.raises(UnsafeProductionSettingsError, match="RATE_LIMIT_SIGNUP_ENABLED"):
        _check(rate_limit_settings=RateLimitSettings(SIGNUP_ENABLED=False))


@pytest.mark.story("SEC.D1.AT.J2.A1")
@pytest.mark.story("SEC.D1.AT.J2.A4")
def test_production_refuses_the_request_limits_switched_off() -> None:
    with pytest.raises(UnsafeProductionSettingsError, match="RATE_LIMIT_REQUESTS_ENABLED"):
        _check(rate_limit_settings=RateLimitSettings(REQUESTS_ENABLED=False))


@pytest.mark.story("SEC.D1.AT.J2.A2")
def test_production_refuses_the_body_size_limit_switched_off() -> None:
    with pytest.raises(UnsafeProductionSettingsError, match="RATE_LIMIT_BODY_SIZE_ENABLED"):
        _check(rate_limit_settings=RateLimitSettings(BODY_SIZE_ENABLED=False))


@pytest.mark.story("SEC.D1.AT.J2.A3")
def test_production_refuses_the_overload_guard_switched_off() -> None:
    with pytest.raises(UnsafeProductionSettingsError, match="RATE_LIMIT_OVERLOAD_GUARD_ENABLED"):
        _check(rate_limit_settings=RateLimitSettings(OVERLOAD_GUARD_ENABLED=False))


@pytest.mark.story("SEC.D2.AT.J1.A3")
def test_production_refuses_the_security_headers_switched_off() -> None:
    with pytest.raises(UnsafeProductionSettingsError, match="SECURITY_HEADERS_ENABLED"):
        _check(security_headers_settings=SecurityHeadersSettings(ENABLED=False))


@pytest.mark.story("SEC.D3.AT.J1.A5")
@pytest.mark.parametrize(
    "metrics_token",
    [
        pytest.param("", id="empty"),
        pytest.param("x" * 31, id="shorter_than_32_characters"),
    ],
)
def test_production_refuses_metrics_without_a_strong_token(metrics_token: str) -> None:
    # Decision 65. With no token, /metrics answers anyone: every route, how busy it is and which
    # errors happen. A short one can be guessed, so it needs the same 32 characters as JWT_SECRET
    # and PASSWORD_PEPPER.
    with pytest.raises(UnsafeProductionSettingsError, match="METRICS_TOKEN"):
        _check(metrics_token=metrics_token)


@pytest.mark.story("SEC.D2.AT.J1.A6")
def test_production_refuses_the_absolute_session_lifetime_switched_off() -> None:
    with pytest.raises(UnsafeProductionSettingsError, match="SESSION_ABSOLUTE_TTL_ENABLED"):
        _check(session_settings=SessionSettings(ABSOLUTE_TTL_ENABLED=False))


@pytest.mark.story("SEC.D2.AT.J1.A4")
def test_production_refuses_a_session_cookie_scripts_can_read() -> None:
    # COOKIE_HTTPONLY=false lets JavaScript in the page read the session cookie, so any script an
    # attacker slips into a page could copy it and send it to them.
    with pytest.raises(UnsafeProductionSettingsError, match="COOKIE_HTTPONLY"):
        _check(cookie_httponly=False)


@pytest.mark.story("SEC.D3.AT.J1.A1")
def test_production_refuses_debug_mode() -> None:
    # APP_DEBUG_MODE=true turns on debug error pages that show tracebacks: the code, the libraries
    # and their versions, a map for anyone looking for something to attack.
    with pytest.raises(UnsafeProductionSettingsError, match="APP_DEBUG_MODE"):
        _check(debug_mode=True)


@pytest.mark.story("SEC.D7.OP.J1.A3")
def test_production_refuses_the_placeholder_jwt_secret() -> None:
    # The JWT secret signs every session token. Still the public placeholder, anyone could sign a
    # token of their own and log in as anyone.
    with pytest.raises(UnsafeProductionSettingsError, match="JWT_SECRET"):
        _check(jwt_secret=PLACEHOLDER_JWT_SECRET)


@pytest.mark.story("SEC.D7.OP.J1.A3")
def test_production_refuses_the_placeholder_password_pepper() -> None:
    # The pepper is mixed into every password hash so a stolen copy of the database alone isn't
    # enough to start guessing passwords. A public placeholder pepper gives that protection away.
    with pytest.raises(UnsafeProductionSettingsError, match="PASSWORD_PEPPER"):
        _check(pepper=PLACEHOLDER_PEPPER)


@pytest.mark.story("SEC.D7.OP.J1.A3")
def test_production_refuses_the_example_database_password() -> None:
    # env.example ships POSTGRES_PASSWORD=password. On a real server that's the first password
    # anyone would try against the database.
    with pytest.raises(UnsafeProductionSettingsError, match="POSTGRES_PASSWORD"):
        _check(db_password=EXAMPLE_DB_PASSWORD)


@pytest.mark.story("SEC.D5.SY.J1.A2")
def test_production_refuses_the_console_email_sender() -> None:
    # EMAIL_USE_CONSOLE=true (also the code's default) writes every email into the log instead of
    # sending it: real users never get their emails, and anything in an email, such as a future
    # password-reset link, ends up readable by anyone who can read the logs.
    with pytest.raises(UnsafeProductionSettingsError, match="EMAIL_USE_CONSOLE"):
        _check(email_use_console=True)


@pytest.mark.story("SEC.D5.SY.J1.A2")
def test_production_refuses_sql_echo() -> None:
    # SQLA_ECHO=true writes every SQL statement and its values into the log, including password
    # hashes and tokens, which must never appear in a log.
    with pytest.raises(UnsafeProductionSettingsError, match="SQLA_ECHO"):
        _check(sqla_echo=True)


@pytest.mark.story("SEC.D2.AT.J1.A1")
@pytest.mark.story("SEC.D2.AT.J1.A4")
@pytest.mark.story("SEC.D3.AT.J1.A1")
@pytest.mark.story("SEC.D7.OP.J1.A3")
@pytest.mark.story("SEC.D5.SY.J1.A2")
def test_production_names_every_unsafe_setting_in_one_error() -> None:
    # An operator should fix everything in one go, not discover one problem per restart.
    with pytest.raises(UnsafeProductionSettingsError) as refused:
        _check(
            debug_mode=True,
            cookie_secure=False,
            cookie_httponly=False,
            cookie_path="/api",
            csrf_enabled=False,
            jwt_secret=PLACEHOLDER_JWT_SECRET,
            pepper=PLACEHOLDER_PEPPER,
            db_password=EXAMPLE_DB_PASSWORD,
            email_use_console=True,
            sqla_echo=True,
        )

    message = str(refused.value)
    for setting in (
        "COOKIE_SECURE",
        "COOKIE_HTTPONLY",
        "COOKIE_PATH",
        "CSRF_ENABLED",
        "APP_DEBUG_MODE",
        "JWT_SECRET",
        "PASSWORD_PEPPER",
        "POSTGRES_PASSWORD",
        "EMAIL_USE_CONSOLE",
        "SQLA_ECHO",
    ):
        assert setting in message
