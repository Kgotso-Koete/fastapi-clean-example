"""
GlobalExceptionMiddleware, the catch-all for errors nothing else handled (docs/plans/17-security.md,
Step 3b; SEC.D3.AT.J1.A2).

SEC.D3.AT.J1.A2, an abuse case: an attacker wants to read exception text in a 500 response, so that
they learn the code and libraries to aim at. The catch-all answers with a fixed JSON message, and
the full error goes to the log and the alert instead.

It also has to cope with an error that arrives after a response has already started. The public
API is its own app, mounted inside the private one, and its built-in error handler answers first
and then raises the error again, so servers can log it. Sending a second response then would make
uvicorn raise "response already started" and log a second traceback for the same error. So once a
response has started, the catch-all only logs and alerts: what the client got stays as it was.

These tests run the middleware on its own, around a small ASGI app that fails the way each case
needs, with a send that records every message (the way the server would receive them).
"""

import json
from typing import Any

import pytest
from starlette.middleware.body_limit import _RequestBodyLimitResponseSent
from starlette.types import Message, Receive, Scope, Send

from app.base.inbound.http.errors.alerting import AlertCooldown
from app.base.inbound.http.errors.exception_middleware import GlobalExceptionMiddleware

pytestmark = pytest.mark.story("SEC.D3.AT.J1.A2")

_SECRET_DETAIL = "secret detail the client must never see"


def _scope() -> Scope:
    """A plain GET, as the server hands it to the app."""
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/boom/",
        "raw_path": b"/boom/",
        "root_path": "",
        "query_string": b"",
        "headers": [],
        "client": ("203.0.113.7", 51000),
        "server": ("test", 80),
        "state": {},
    }


async def _receive() -> Message:
    return {"type": "http.request", "body": b"", "more_body": False}


def _middleware(app: Any) -> GlobalExceptionMiddleware:
    # Alerts off: these tests are about the response and the log line, not the email.
    return GlobalExceptionMiddleware(
        app, alert_enabled=False, alert_to_emails=(), alert_cooldown=AlertCooldown(cooldown_s=60)
    )


async def test_an_error_before_any_response_gets_the_fixed_json_500() -> None:
    # Built before plan 17 (plan 2), so this passed on its first run: there was no RED to see.
    async def failing_app(scope: Scope, receive: Receive, send: Send) -> None:
        raise ValueError(_SECRET_DETAIL)

    sent: list[Message] = []

    async def send(message: Message) -> None:
        sent.append(message)

    await _middleware(failing_app)(_scope(), _receive, send)

    start, body = sent[0], sent[1]
    assert start["status"] == 500
    assert json.loads(body["body"]) == {"code": "HTTP_500_INTERNAL_SERVER_ERROR", "message": "Internal server error"}
    assert _SECRET_DETAIL not in body["body"].decode()


async def test_an_error_after_the_response_started_is_logged_and_nothing_more_is_sent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # The mounted public API's own error handler has already answered, then raises the error again.
    async def answers_then_raises(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 500, "headers": []})
        await send({"type": "http.response.body", "body": b"already answered"})
        raise ValueError(_SECRET_DETAIL)

    sent: list[Message] = []

    async def send(message: Message) -> None:
        sent.append(message)

    # No exception comes out: the server gets nothing to log a second time.
    await _middleware(answers_then_raises)(_scope(), _receive, send)

    # Only the response that was already on its way: no second one.
    assert [message["type"] for message in sent] == ["http.response.start", "http.response.body"]
    # The error is still logged once, with its traceback, for whoever investigates.
    [record] = [record for record in caplog.records if record.getMessage() == "Unhandled exception"]
    assert record.exc_info is not None
    assert isinstance(record.exc_info[1], ValueError)


@pytest.mark.story("FIL.D5.AT.J1.A3")
async def test_starlettes_413_already_sent_signal_passes_through_and_is_no_crash(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # A body over a route's limit (docs/plans/12-file-storage.md, Step 6i; Decision 32): Starlette's
    # body limiter sends the 413, then raises this signal for its own outer limiter to drop
    # (starlette/middleware/body_limit.py). A client's too-large body is no server crash, so the
    # catch-all passes the signal on untouched: no "Unhandled exception" log, no crash count, no
    # alert email, and nothing more sent.
    async def refuses_a_body_too_large(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 413, "headers": []})
        await send({"type": "http.response.body", "body": b"Content Too Large"})
        raise _RequestBodyLimitResponseSent

    sent: list[Message] = []

    async def send(message: Message) -> None:
        sent.append(message)

    with pytest.raises(_RequestBodyLimitResponseSent):
        await _middleware(refuses_a_body_too_large)(_scope(), _receive, send)

    assert [message["type"] for message in sent] == ["http.response.start", "http.response.body"]
    assert not [record for record in caplog.records if record.getMessage() == "Unhandled exception"]
