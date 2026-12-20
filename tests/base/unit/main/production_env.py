"""
A safe production environment, for the tests that start a real program with ENVIRONMENT=production
(docs/plans/17-security.md, Step 0b and Decision 22).

The settings loaders read environment variables first and the project's .env file second
(src/app/base/main/config/loader.py), so a test that sets only one variable would quietly pick up
the rest from whatever .env happens to be on the computer running it. These tests set every value
the production safety check looks at, plus the database settings that have no default, so the
result never depends on someone's .env.

Two of the code's own defaults are unsafe in production, so they are stated here explicitly:
COOKIE_SECURE defaults to false (a laptop runs over plain HTTP) and EMAIL_USE_CONSOLE defaults to
true (a laptop prints emails instead of sending them).

A test copies this dict and changes the one value it is about, so it shows the program refusing for
that one reason only. Test-support code, so it has no tests of its own (AGENTS.md 2.1).
"""

SAFE_PRODUCTION_ENV: dict[str, str] = {
    # The one switch that turns the check on. No APP_ prefix: it's the bare variable Docker Compose,
    # the Makefile and the Dockerfile already read (AppSettings.ENVIRONMENT).
    "ENVIRONMENT": "production",
    # No tracebacks shown to whoever triggers an error.
    "APP_DEBUG_MODE": "false",
    # The session cookie travels only over HTTPS and stays hidden from scripts in the page.
    "COOKIE_SECURE": "true",
    "COOKIE_HTTPONLY": "true",
    # Real-looking secrets of 32 characters or more, nothing like env.example's REPLACE_THIS_WITH_...
    "JWT_SECRET": "a-real-jwt-secret-of-at-least-32-characters-0001",
    "PASSWORD_PEPPER": "a-real-pepper-value-of-at-least-32-characters-0002",
    # The database settings have no defaults, so the loader refuses to start without them. Nothing
    # here connects to a database: the host is never reached.
    "POSTGRES_DB": "app",
    "POSTGRES_HOST": "db",
    "POSTGRES_PORT": "5432",
    "POSTGRES_USER": "app",
    # Anything but env.example's "password".
    "POSTGRES_PASSWORD": "a-real-database-password-0003",
    # Emails are really sent (over SMTP), never written into the log.
    "EMAIL_USE_CONSOLE": "false",
    # SQL statements and their values stay out of the log.
    "SQLA_ECHO": "false",
    # /metrics answers only to whoever sends this token (docs/plans/17-security.md, Decision 65).
    "METRICS_TOKEN": "a-real-metrics-token-of-at-least-32-characters-0004",
}
