import logging
from collections.abc import Sequence

from prometheus_client import Counter

# Private to Starlette (the leading underscore), and the only way to tell its "413 already sent"
# signal from a crash. Starlette is pinned to an exact version (AGENTS.md Clause 7.8), and
# test_starlettes_413_already_sent_signal_passes_through_and_is_no_crash fails if an upgrade
# renames it.
from starlette.middleware.body_limit import _RequestBodyLimitResponseSent
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.base.core.common.authorization.current_user_service import CurrentUserService
from app.base.core.common.authorization.exceptions import AuthorizationError
from app.base.core.common.ports.email_sender import EmailSender
from app.base.inbound.http.errors.alerting import AlertCooldown, RequestUserContext, build_error_alert_email
from app.base.inbound.http.errors.internal_server_error import internal_server_error_response
from app.base.outbound.auth_ctx.exceptions import AuthenticationError

logger = logging.getLogger(__name__)

# Counts every exception that reaches the global catch-all handler below —
# i.e. genuine server-side failures, never the mapped business exceptions
# that already resolve to their own 4xx responses via fastapi-error-map.
# Scrape via /metrics; graph/alert on it in Prometheus/Grafana as
# `rate(app_unhandled_exceptions_total[5m])` by `exception_type`.
UNHANDLED_EXCEPTIONS_TOTAL = Counter(
    "app_unhandled_exceptions_total",
    "Total unhandled exceptions that reached the global exception handler.",
    ["exception_type"],
)


class GlobalExceptionMiddleware:
    """Pure ASGI middleware that catches unhandled exceptions.

    Replaces ``@app.exception_handler(Exception)`` to avoid the duplicate
    traceback problem.  When ``AuthCookieMiddleware`` (a ``BaseHTTPMiddleware``
    subclass) sits above Starlette's router-level ``ExceptionMiddleware``,
    ``call_next`` re-raises the original exception even after
    ``ExceptionMiddleware`` has already handled it, which then reaches
    ``ServerErrorMiddleware`` and uvicorn, producing a second traceback.

    As a pure ASGI middleware registered *above* ``AuthCookieMiddleware`` in
    the stack, this catches the exception before it can propagate further.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        alert_enabled: bool,
        alert_to_emails: Sequence[str],
        alert_cooldown: AlertCooldown,
        alert_cc_emails: Sequence[str] = (),
        alert_bcc_emails: Sequence[str] = (),
    ) -> None:
        self.app = app
        self._alert_enabled = alert_enabled
        self._alert_to_emails = alert_to_emails
        self._alert_cc_emails = alert_cc_emails
        self._alert_bcc_emails = alert_bcc_emails
        self._alert_cooldown = alert_cooldown

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # Whether a response has started on its way to the client (docs/plans/17-security.md,
        # Step 3b). The mounted public API's own error handler answers a crash first and then
        # raises it again, so servers can log it; a second response then would make uvicorn raise
        # "response already started" and log a second traceback for the same error.
        response_started = False

        async def send_noting_the_start(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, send_noting_the_start)
        except _RequestBodyLimitResponseSent:
            # Not a crash (docs/plans/12-file-storage.md, Step 6i; Decision 32): a body over a
            # route's limit has already been answered with 413, and Starlette raises this signal for
            # its own outer body limiter to drop. Passed on untouched: no log, count or alert.
            raise
        except Exception as exc:
            request = Request(scope)
            # Logged, counted and alerted on either way.
            await self._handle(request, exc)
            if response_started:
                # The client already has its answer: send nothing more, and raise nothing.
                return
            response = await internal_server_error_response(request, exc)
            await response(scope, receive, send)

    async def _handle(self, request: Request, exc: Exception) -> None:
        exception_type = type(exc).__name__
        user_context = await _try_get_request_user_context(request)
        # exc_info=exc attaches the traceback explicitly. This used to be
        # logger.exception(...), which only works because _handle happens to
        # run inside __call__'s `except` block; ruff's LOG004 rule can't see
        # that, and its autofix turned it into a bare logger.error(...), which
        # silently dropped the traceback. Passing the exception itself is
        # correct wherever _handle is called from (the original author made
        # the same change upstream), and
        # test_unhandled_exception_is_logged_with_its_traceback pins it.
        logger.error(
            "Unhandled exception",
            exc_info=exc,
            extra={
                "exception_type": exception_type,
                "path": request.url.path,
                "method": request.method,
                **user_context.as_log_fields(),
            },
        )
        UNHANDLED_EXCEPTIONS_TOTAL.labels(exception_type=exception_type).inc()

        if self._alert_enabled and self._alert_cooldown.should_send(exception_type):
            await _try_send_alert_email(
                request,
                exc,
                to_emails=self._alert_to_emails,
                cc_emails=self._alert_cc_emails,
                bcc_emails=self._alert_bcc_emails,
                user_context=user_context,
            )


async def _try_get_request_user_context(request: Request) -> RequestUserContext:
    """
    Best-effort: resolving identity must never crash error handling itself.
    If the original failure already broke the request's DB session, or the
    DB itself is down, this degrades to "unknown" rather than blocking the
    500 response or masking the real error with a new one.
    """
    try:
        current_user_service = await request.state.dishka_container.get(CurrentUserService)
        user = await current_user_service.get_current_user()
    except (AuthenticationError, AuthorizationError):
        # AuthenticationError: no session at all (no cookie, unknown session, expired).
        # AuthorizationError: session was valid, but the user behind it has since
        # been deleted/deactivated. Both mean "no usable identity for this request".
        return RequestUserContext(status="anonymous")
    except Exception:
        logger.debug("Could not resolve current user for error context", exc_info=True)
        return RequestUserContext(status="unknown")

    return RequestUserContext(
        status="authenticated",
        user_id=str(user.id_),
        username=user.username.value,
        email=user.email.value,
        phone_number=user.phone_number.value,
    )


async def _try_send_alert_email(
    request: Request,
    exc: Exception,
    *,
    to_emails: Sequence[str],
    cc_emails: Sequence[str],
    bcc_emails: Sequence[str],
    user_context: RequestUserContext,
) -> None:
    """Best-effort: a broken alert channel must never break error handling itself."""
    try:
        email_sender = await request.state.dishka_container.get(EmailSender)
        subject, html_body = build_error_alert_email(exc, request, user_context)
        await email_sender.send(
            to_emails=to_emails,
            subject=subject,
            html_body=html_body,
            cc_emails=cc_emails,
            bcc_emails=bcc_emails,
        )
    except Exception:
        logger.exception("Failed to send critical-error alert email")
