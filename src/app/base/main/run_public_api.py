from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any

from dishka import Provider, make_async_container
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.base.inbound.http.body_size_limit_middleware import BodySizeLimitMiddleware
from app.base.inbound.http.errors.internal_server_error import internal_server_error_response
from app.base.inbound.http.metrics_token_middleware import MetricsTokenMiddleware
from app.base.inbound.http.overload_guard_middleware import OverloadGuardMiddleware
from app.base.inbound.http.public_api.router import make_public_router
from app.base.inbound.http.request_limits_middleware import RequestLimitsMiddleware
from app.base.inbound.http.security_headers_middleware import SecurityHeadersMiddleware
from app.base.main.config.loader import (
    load_api_key_settings,
    load_app_settings,
    load_metrics_settings,
    load_password_hasher_settings,
    load_postgres_settings,
    load_rate_limit_settings,
    load_redis_settings,
    load_security_headers_settings,
    load_sqla_settings,
    load_storage_settings,
)
from app.base.main.config.production_safety import check_production_safety_from_environment
from app.base.main.config.settings import (
    ApiKeySettings,
    AppSettings,
    MetricsSettings,
    PasswordHasherSettings,
    PostgresSettings,
    RateLimitSettings,
    RedisSettings,
    SecurityHeadersSettings,
    SqlaSettings,
)
from app.base.main.ioc.public_api import get_public_api_providers
from app.base.main.modules import UNITS, Unit, collect_routers, collect_table_mappings
from app.base.main.run import (
    document_upload_max_body_bytes,
    image_upload_max_body_bytes,
    make_app,
    make_lifespan,
)
from app.shared.main.config.settings import StorageSettings


def make_public_api_app(
    *di_providers: Provider,
    # The registered units to build the public API with (docs/plans/16-modular-monolith.md,
    # "The registry"), as in make_app: production takes every unit in UNITS.
    units: Sequence[Unit] = UNITS,
    password_hasher_settings: PasswordHasherSettings | None = None,
    postgres_settings: PostgresSettings | None = None,
    sqla_settings: SqlaSettings | None = None,
    api_key_settings: ApiKeySettings | None = None,
    # The login limits on the route that issues an API key, and where their counts are kept
    # (docs/plans/17-security.md, Decisions 61 and 62).
    rate_limit_settings: RateLimitSettings | None = None,
    redis_settings: RedisSettings | None = None,
    # Where stored files' links point (docs/plans/12-file-storage.md, Decision 34): the profile
    # shows the user's picture.
    storage_settings: StorageSettings | None = None,
) -> FastAPI:
    """Pass providers to override existing ones for testing."""
    if storage_settings is None:
        storage_settings = load_storage_settings()
    if rate_limit_settings is None:
        rate_limit_settings = load_rate_limit_settings()
    if redis_settings is None:
        redis_settings = load_redis_settings()
    if password_hasher_settings is None:
        password_hasher_settings = load_password_hasher_settings()
    if postgres_settings is None:
        postgres_settings = load_postgres_settings()
    if sqla_settings is None:
        sqla_settings = load_sqla_settings()
    if api_key_settings is None:
        api_key_settings = load_api_key_settings()

    app = FastAPI(
        title="Public API",
        summary="API-key-authenticated surface for programmatic integrations.",
        # Always reachable, unlike the private app's ENVIRONMENT-gated
        # /docs (see make_app() in run.py) -- the point of this feature is
        # that a customer integrating against this API can read its docs
        # regardless of this deployment's ENVIRONMENT.
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=make_lifespan(  # reused, unmodified, from main/run.py
            table_mappings=collect_table_mappings(unit.TABLE_MAPPINGS for unit in units),
        ),
        # Every /public route's body limit, plan 17's RATE_LIMIT_MAX_BODY_BYTES
        # (docs/plans/12-file-storage.md, Decisions 28 and 29): the private app's front door now lets
        # in an upload's larger body, and no /public route takes one. Mounted inside the private
        # app's middlewares, so a 413 from here still gets the app's error shape.
        max_body_size=rate_limit_settings.MAX_BODY_BYTES if rate_limit_settings.BODY_SIZE_ENABLED else None,
    )
    container = make_async_container(
        # The same units as its routers below, so a unit's public routes and
        # their bindings come and go together.
        *get_public_api_providers(units),
        *di_providers,
        context={
            PasswordHasherSettings: password_hasher_settings,
            PostgresSettings: postgres_settings,
            SqlaSettings: sqla_settings,
            ApiKeySettings: api_key_settings,
            RateLimitSettings: rate_limit_settings,
            RedisSettings: redis_settings,
            StorageSettings: storage_settings,
        },
    )
    setup_dishka(container, app)
    # A crash here answers with the private app's exact 500 body, not Starlette's plain text
    # (docs/plans/17-security.md, Step 3b; SEC.D3.AT.J1.A2): the private and public APIs keep
    # perfect parity in their JSON responses. Starlette sends this answer and then raises the error
    # again, so the private app's GlobalExceptionMiddleware, outside the mount, logs and alerts on
    # it as for any crash, and sends nothing more.
    app.add_exception_handler(Exception, internal_server_error_response)
    # Each registered unit's public routers (plan 16, "The registry"), so an
    # app built without a unit serves none of its public routes.
    app.include_router(make_public_router(module_routers=collect_routers(unit.make_public_routers() for unit in units)))
    return app


def make_app_with_public_api(
    *di_providers: Provider,
    # The security headers' switch (docs/plans/17-security.md, Decision 55). Only this function
    # adds the headers, so their settings stop here rather than going on to make_app().
    security_headers_settings: SecurityHeadersSettings | None = None,
    # The token /metrics asks for (docs/plans/17-security.md, Decision 65); like the security
    # headers, only this function uses it.
    metrics_settings: MetricsSettings | None = None,
    **make_app_kwargs: Any,
) -> FastAPI:
    """The real process entrypoint (see docker-entrypoint.sh) -- composes
    the existing, unmodified make_app() with the new public sub-app, by
    addition only, never by editing it."""
    # The production safety check (docs/plans/17-security.md, Step 0b; Decision 22), first of
    # all. Like `nginx -t` refusing to reload a broken config, the web app checks its settings
    # before anything is built: with ENVIRONMENT=production and an unsafe setting (a session
    # cookie sent over plain HTTP, env.example's placeholder secrets, emails written into the log)
    # it raises here, naming every problem, so the container exits before serving one request and
    # the reason is the last thing in `docker compose logs app`. In development it does nothing.
    check_production_safety_from_environment()

    # The app settings are needed below for the trusted-proxy list, so load
    # them here when the caller didn't pass them, and hand the same object on
    # to make_app(), which then doesn't load them a second time.
    app_settings: AppSettings | None = make_app_kwargs.get("app_settings")
    if app_settings is None:
        app_settings = load_app_settings()
        make_app_kwargs["app_settings"] = app_settings
    # The same for the rate-limit settings, needed below for the body size limit and the overload
    # guard.
    rate_limit_settings: RateLimitSettings | None = make_app_kwargs.get("rate_limit_settings")
    if rate_limit_settings is None:
        rate_limit_settings = load_rate_limit_settings()
        make_app_kwargs["rate_limit_settings"] = rate_limit_settings
    # The same for the storage settings, needed below for the largest upload (docs/plans/
    # 12-file-storage.md, Decision 29).
    storage_settings: StorageSettings | None = make_app_kwargs.get("storage_settings")
    if storage_settings is None:
        storage_settings = load_storage_settings()
        make_app_kwargs["storage_settings"] = storage_settings
    if security_headers_settings is None:
        security_headers_settings = load_security_headers_settings()
    if metrics_settings is None:
        metrics_settings = load_metrics_settings()
    app = make_app(*di_providers, **make_app_kwargs)
    # The same rate-limit settings as the private app's, so the HTTP login and the public API's
    # route that issues a key count under the same rules (docs/plans/17-security.md, Decision 61).
    public_app = make_public_api_app(rate_limit_settings=rate_limit_settings, storage_settings=storage_settings)
    app.mount("/public", public_app)

    # Starlette's Mount does not forward the ASGI `lifespan` protocol to a
    # mounted sub-application -- it only routes http/websocket scopes by
    # path -- so public_app's own lifespan (and its container's
    # startup/shutdown) would silently never run if left as-is. Compose
    # both lifespans explicitly instead of editing anything in run.py.
    main_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def combined_lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with main_lifespan(app), public_app.router.lifespan_context(public_app):
            yield

    app.router.lifespan_context = combined_lifespan

    _add_protective_middlewares(
        app,
        app_settings=app_settings,
        rate_limit_settings=rate_limit_settings,
        security_headers_settings=security_headers_settings,
        metrics_settings=metrics_settings,
        # The largest body any route takes (docs/plans/12-file-storage.md, Decisions 2 and 29): the
        # front door's limit. Every other route keeps RATE_LIMIT_MAX_BODY_BYTES, set on the app.
        largest_body_bytes=max(
            rate_limit_settings.MAX_BODY_BYTES,
            document_upload_max_body_bytes(storage_settings),
            image_upload_max_body_bytes(storage_settings),
        ),
    )
    return app


def _add_protective_middlewares(
    app: FastAPI,
    *,
    app_settings: AppSettings,
    rate_limit_settings: RateLimitSettings,
    security_headers_settings: SecurityHeadersSettings,
    metrics_settings: MetricsSettings,
    largest_body_bytes: int,
) -> None:
    """
    The protections in front of the whole app, the private one and /public alike, in the order they
    run (docs/plans/17-security.md). A function of its own, split out of make_app_with_public_api
    when the metrics token (Decision 65) made that function one branch too long for ruff's
    complexity limit; the lines below are unchanged.
    """
    # Each middleware below has its switch (docs/plans/17-security.md, Decision 55): switched off,
    # it isn't added at all, so the request goes on as if it weren't there. The others keep their
    # order. Production refuses to start with any switch off (production_safety.py).

    # /metrics answers only to whoever sends METRICS_TOKEN (docs/plans/17-security.md, Step 3f;
    # Decision 65; SEC.D3.AT.J1.A5), like an nginx location that returns 404 without the right
    # Authorization header. Added first, so it runs last of these: a script guessing tokens is
    # counted by the request limits like any caller. With no token, as on a laptop, it isn't added
    # and /metrics stays open for the local Prometheus; production refuses to start that way.
    if metrics_settings.TOKEN:
        app.add_middleware(MetricsTokenMiddleware, token=metrics_settings.TOKEN)

    # The body size limit (docs/plans/17-security.md, Step 1h; Decision 40), like nginx's
    # `client_max_body_size`: a body bigger than RATE_LIMIT_MAX_BODY_BYTES gets 413, in the app's
    # usual error shape, before it's read into memory, on the private app and on /public alike.
    # Added before the request limits, so it runs just after them: a request refused for its size
    # has still been counted.
    # Since docs/plans/12-file-storage.md (Decisions 28 and 29), this front door lets in the largest
    # body any route takes, an upload's; each route's own limit, 1 MiB for all but an upload, is set
    # on the app and its routes, and this middleware still gives every 413 the app's error shape.
    if rate_limit_settings.BODY_SIZE_ENABLED:
        app.add_middleware(BodySizeLimitMiddleware, max_body_size=largest_body_bytes)

    # The request limits (docs/plans/17-security.md, Step 1g; Decision 37), like nginx's
    # `limit_req` on the whole server: every request but the health probes, on the private app and
    # on /public alike, is counted per IP address and per API key, and refused with 429 past a
    # limit, before any route runs. Added before ProxyHeadersMiddleware, so it runs after it (with
    # only the overload guard between them) and counts the real caller, never a forged
    # X-Forwarded-For.
    if rate_limit_settings.REQUESTS_ENABLED:
        app.add_middleware(RequestLimitsMiddleware)

    # The overload guard (docs/plans/17-security.md, Step 1i; Decisions 41 to 43), like nginx's
    # `limit_conn`: past RATE_LIMIT_MAX_REQUESTS_IN_FLIGHT requests at once in this process, a new
    # one gets 503 with Retry-After: 1 straight away, instead of waiting in a queue. The health
    # probes always get through. Added just before ProxyHeadersMiddleware, so it runs just after it
    # and before the request limits: a 503 costs no database write, and the request limits' own
    # work is part of what it caps.
    if rate_limit_settings.OVERLOAD_GUARD_ENABLED:
        app.add_middleware(OverloadGuardMiddleware, max_requests_in_flight=rate_limit_settings.MAX_REQUESTS_IN_FLIGHT)

    # The front-door check on who is really calling (docs/plans/17-security.md,
    # Step 0a). Behind a reverse proxy (our nginx, a cloud load balancer) every
    # connection comes from the proxy, which writes the real caller's address
    # into the X-Forwarded-For header. That header is just text anyone can
    # type, so it's believed only when the connection comes straight from an
    # address on APP_TRUSTED_PROXIES; then the caller is read from the right
    # of the header, skipping our own proxies, so a fake address a client put
    # at the start is ignored. For everyone else the header changes nothing.
    #
    # Added last, so it runs first: everything after it (the cookie handling,
    # the error alerts, plan 17's per-IP rate limits) sees the real caller, on
    # the private app and on /public alike. It's uvicorn's own, well-tested
    # middleware; uvicorn's built-in copy is switched off in
    # docker-entrypoint.sh (--no-proxy-headers), so this list is the only one
    # (plan 17, Decision 19).
    app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=app_settings.TRUSTED_PROXIES)

    # The security headers (docs/plans/17-security.md, Step 2d; SEC.D2.AT.J1.A3), like a block of
    # nginx `add_header` lines on the whole server: nosniff, no framing, no referrer, no caching
    # and a strict Content-Security-Policy on every response, and HSTS in production only.
    # Added after ProxyHeadersMiddleware, so it runs before it and wraps everything: the 503, 429
    # and 413 the middlewares above answer with carry the headers too.
    if security_headers_settings.ENABLED:
        app.add_middleware(SecurityHeadersMiddleware, hsts=app_settings.ENVIRONMENT == "production")
