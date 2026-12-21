"""
The production safety check (docs/plans/17-security.md, Step 0b; Decisions 2 and 20).

Some settings are fine on a laptop but dangerous on a real server. Like `nginx -t`, which refuses
to reload a broken config, this check reads the settings the app has already loaded and, with
ENVIRONMENT=production, refuses to start when any of them is unsafe. It names every problem it
found in one error, so an operator fixes them all in one go instead of one per restart.
Development is never blocked: a laptop runs over plain HTTP and uses env.example's values, and
the template has to work out of the box.

Deliberately NOT checked (Decision 20): an empty REDIS_PASSWORD (giving Redis a password needs a
Docker change that was deferred, Decision 13), APP_LOGGING_LEVEL=DEBUG (noisier logs, not a danger
on its own) and COOKIE_SAMESITE=none (plan 18's frontend may legitimately need it).
"""

from app.base.main.config.loader import (
    load_app_settings,
    load_cookie_settings,
    load_csrf_settings,
    load_email_settings,
    load_jwt_settings,
    load_metrics_settings,
    load_password_hasher_settings,
    load_postgres_settings,
    load_rate_limit_settings,
    load_security_headers_settings,
    load_session_settings,
    load_sqla_settings,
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

# Every secret placeholder in env.example starts with this, so one prefix catches the placeholders
# there today and any added later. This repository is public: anyone can read those values, so a
# server still using one has, in effect, no secret at all.
_PLACEHOLDER_PREFIX = "REPLACE_THIS_WITH_"

# The database password env.example ships (POSTGRES_PASSWORD=password). Fine for a local Postgres
# in Docker on a laptop; on a real server it's the first password anyone would try.
_EXAMPLE_POSTGRES_PASSWORD = "password"  # noqa: S105 -- a public value the check refuses, not a secret

# The shortest secret the app accepts: JwtSettings and PasswordHasherSettings refuse anything
# shorter (256 bits, RFC 7518 section 3.2). The metrics token is held to the same length.
_MIN_SECRET_LENGTH = 32


class UnsafeProductionSettingsError(RuntimeError):
    """
    Raised when ENVIRONMENT=production is set together with a setting that is only safe on a
    laptop. The message names every such setting, each with the reason in plain words.
    """


def check_production_safety(
    *,
    app_settings: AppSettings,
    cookie_settings: CookieSettings,
    csrf_settings: CsrfSettings,
    jwt_settings: JwtSettings,
    password_hasher_settings: PasswordHasherSettings,
    postgres_settings: PostgresSettings,
    email_settings: EmailSettings,
    sqla_settings: SqlaSettings,
    rate_limit_settings: RateLimitSettings,
    session_settings: SessionSettings,
    security_headers_settings: SecurityHeadersSettings,
    metrics_settings: MetricsSettings,
) -> None:
    """
    Does nothing outside production. In production, raises UnsafeProductionSettingsError naming
    every unsafe setting it finds. The settings are passed in rather than read from the
    environment here, so the check has no hidden inputs and each entrypoint (the web app, the
    worker, the CLI) hands over the settings it actually runs with.
    """
    if app_settings.ENVIRONMENT != "production":
        return

    # A checklist: each entry is (is this setting unsafe?, "the setting the operator would type in
    # .env: why it's refused"). Adding a check later is one more entry here.
    unsafe_settings = (
        # The session cookie is what keeps a user logged in. Without the Secure flag the browser
        # also sends it over plain HTTP, where anyone on the same network (a café's Wi-Fi) can read
        # it and act as that user.
        (
            not cookie_settings.SECURE,
            "COOKIE_SECURE=false: the session cookie would also be sent over plain HTTP",
        ),
        # In production the session cookie is named __Host-... (Decision 52, session_cookie.py),
        # and a browser accepts a __Host- cookie only with Path=/. With any other path it would
        # drop the cookie, and nobody could stay logged in.
        (
            cookie_settings.PATH != "/",
            "COOKIE_PATH: must be / in production, the only path a __Host- session cookie may have",
        ),
        # The CSRF check's switch (Decision 55) exists to compare the app with and without the check
        # on a laptop. Left off on a real server, any site a logged-in user visits could make their
        # browser change their account.
        (
            not csrf_settings.ENABLED,
            "CSRF_ENABLED=false: other sites could make a logged-in user's browser change their account",
        ),
        # Every other protection's switch (Decision 55), refused off for the same reason: each
        # exists to compare the app with and without its protection on a laptop.
        (
            not rate_limit_settings.LOGIN_ENABLED,
            "RATE_LIMIT_LOGIN_ENABLED=false: anyone could guess passwords without limit",
        ),
        (
            not rate_limit_settings.SIGNUP_ENABLED,
            "RATE_LIMIT_SIGNUP_ENABLED=false: a script could create accounts without limit",
        ),
        (
            not rate_limit_settings.REQUESTS_ENABLED,
            "RATE_LIMIT_REQUESTS_ENABLED=false: one caller could flood the API with requests",
        ),
        (
            not rate_limit_settings.BODY_SIZE_ENABLED,
            "RATE_LIMIT_BODY_SIZE_ENABLED=false: a request of any size would be read into memory",
        ),
        (
            not rate_limit_settings.OVERLOAD_GUARD_ENABLED,
            "RATE_LIMIT_OVERLOAD_GUARD_ENABLED=false: a burst of requests could queue up until the app stalls",
        ),
        (
            not security_headers_settings.ENABLED,
            "SECURITY_HEADERS_ENABLED=false: browsers would get none of the security headers, such as no framing",
        ),
        (
            not session_settings.ABSOLUTE_TTL_ENABLED,
            "SESSION_ABSOLUTE_TTL_ENABLED=false: a stolen session cookie kept busy would never stop working",
        ),
        # /metrics lists every route, how busy it is and which errors happen (Decision 65). Without
        # a token anyone could read it; a short one could be guessed, so it needs the same 32
        # characters as the other secrets.
        (
            len(metrics_settings.TOKEN) < _MIN_SECRET_LENGTH,
            f"METRICS_TOKEN: empty or under {_MIN_SECRET_LENGTH} characters, so anyone could read /metrics",
        ),
        # Without HttpOnly, JavaScript in the page can read the session cookie, so any script an
        # attacker slips into a page could copy it and send it to them.
        (
            not cookie_settings.HTTPONLY,
            "COOKIE_HTTPONLY=false: scripts in a page could read the session cookie",
        ),
        # Debug mode shows tracebacks to whoever triggers an error: the code, the libraries and
        # their versions, a map for anyone looking for something to attack.
        (
            app_settings.DEBUG_MODE,
            "APP_DEBUG_MODE=true: error pages would show tracebacks to anyone",
        ),
        # The JWT secret signs every session token. With the public placeholder, anyone could sign
        # a token of their own and log in as anyone.
        (
            jwt_settings.SECRET.startswith(_PLACEHOLDER_PREFIX),
            "JWT_SECRET: still the env.example placeholder, which anyone can read",
        ),
        # The pepper is mixed into every password hash, so a stolen copy of the database alone
        # isn't enough to start guessing passwords. A public pepper gives that protection away.
        (
            password_hasher_settings.PEPPER.startswith(_PLACEHOLDER_PREFIX),
            "PASSWORD_PEPPER: still the env.example placeholder, which anyone can read",
        ),
        (
            postgres_settings.PASSWORD == _EXAMPLE_POSTGRES_PASSWORD,
            "POSTGRES_PASSWORD: still env.example's 'password', the first one anyone would try",
        ),
        # The console sender writes every email into the log instead of sending it: real users
        # never get their emails, and anything in one (a future password-reset link) is readable
        # by anyone who can read the logs. It's also the code's default, so production must set it
        # to false.
        (
            email_settings.USE_CONSOLE,
            "EMAIL_USE_CONSOLE=true: emails would be written into the log instead of sent",
        ),
        # SQL echo writes every statement and its values into the log, including password hashes
        # and tokens, which must never appear in a log.
        (
            sqla_settings.ECHO,
            "SQLA_ECHO=true: every SQL statement and its values would be written into the log",
        ),
    )
    problems = [message for is_unsafe, message in unsafe_settings if is_unsafe]

    if problems:
        raise UnsafeProductionSettingsError(
            "Refusing to start with ENVIRONMENT=production, because these settings are only safe in "
            "development (docs/plans/17-security.md, Decision 20):\n"
            + "\n".join(f"- {problem}" for problem in problems)
        )


def check_production_safety_from_environment() -> None:
    """
    Runs the check on the settings exactly as the deployment set them: environment variables
    first, then the project's .env file, through the same loaders every program uses
    (docs/plans/17-security.md, Decision 22).

    Each program calls this as the very first thing it does: the web app
    (make_app_with_public_api), the worker (celery_app.py, as Celery imports it) and the CLI
    (root_group). One line each, so a new program only needs one more line.

    Settings a test builds by hand and passes into a program don't go through here; only what the
    environment says does. No real deployment passes settings by hand, so this is what actually
    runs on a server.

    Outside production there is nothing to check, so it stops after reading ENVIRONMENT and loads
    nothing else. The worker runs it as its file is imported, and so does every tool that imports
    the whole app (slotscheck in `make check`). A fresh clone or a CI runner has no .env, so a
    setting with no default, such as JWT_SECRET, couldn't load there.
    """
    app_settings = load_app_settings()
    if app_settings.ENVIRONMENT != "production":
        return
    check_production_safety(
        app_settings=app_settings,
        cookie_settings=load_cookie_settings(),
        csrf_settings=load_csrf_settings(),
        jwt_settings=load_jwt_settings(),
        password_hasher_settings=load_password_hasher_settings(),
        postgres_settings=load_postgres_settings(),
        email_settings=load_email_settings(),
        sqla_settings=load_sqla_settings(),
        rate_limit_settings=load_rate_limit_settings(),
        session_settings=load_session_settings(),
        security_headers_settings=load_security_headers_settings(),
        metrics_settings=load_metrics_settings(),
    )
