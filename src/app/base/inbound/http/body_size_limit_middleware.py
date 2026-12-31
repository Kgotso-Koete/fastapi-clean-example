"""
The request body size limit (docs/plans/17-security.md, Step 1h; SEC.D1.AT.J2.A2; Decision 40).

In nginx terms, this is `client_max_body_size`: a request whose body is bigger than
RATE_LIMIT_MAX_BODY_BYTES gets 413 Content Too Large before the app reads it all into memory, so
an attacker can't exhaust the server's memory by sending huge bodies. The optional nginx in front
(Decision 14) can refuse them too; this is the app's own backstop, which works with or without it.

Two pieces, one inside the other:
- Starlette's own RequestBodyLimitMiddleware does the refusing, the part that is easy to get
  wrong: it refuses on the Content-Length header before reading anything, and counts the bytes as
  they arrive, so a body sent in chunks, or one that lies about its size, is caught too.
- This class wraps it only to change how the refusal looks. Starlette answers in plain text, or
  with FastAPI's {"detail": ...} when the body came in chunks; every other error from this app is
  {"code", "message"}, so any 413 on its way out is swapped for that shape. It matches the status
  code, never Starlette's text, so a change to that text can't break it.

Where it sits: on the outer app in make_app_with_public_api, so it covers the private app and
/public alike, and just after the request limits, so a request refused for its size has still
been counted (Decision 40). No route in this app answers 413 itself; one that ever did would get
this body too.

Since docs/plans/12-file-storage.md (Decisions 28 and 29), the front door's limit is the largest
body any route takes, an upload's; every other route keeps RATE_LIMIT_MAX_BODY_BYTES as its own
limit, and this class still gives each of their 413s the app's shape. A write without its CSRF
token is now refused by the CSRF check (403) before any route reads its body.

Nothing here belongs in core: body size is a rule about bytes on the wire, with no business
decision behind it. Delete this file and its line in make_app_with_public_api, and the app is as
it was.
"""

from typing import Final

from fastapi_error_map import structured
from starlette import status
from starlette.middleware.body_limit import RequestBodyLimitMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

CONTENT_TOO_LARGE_MESSAGE: Final[str] = "Request body is too large."

# The same format as the routers' errors (make_error_aware_router uses structured()): the code is
# the status's name, HTTP_413_CONTENT_TOO_LARGE, and the message the text above. Worked out once.
_CONTENT_TOO_LARGE_BODY: Final = structured()(status.HTTP_413_CONTENT_TOO_LARGE)(Exception(CONTENT_TOO_LARGE_MESSAGE))


class BodySizeLimitMiddleware:
    """A pure ASGI middleware: Starlette's body limit, with its 413 in the app's error shape."""

    def __init__(self, app: ASGIApp, *, max_body_size: int) -> None:
        # Starlette's middleware sits between this one and the app, and does the refusing.
        self.app = RequestBodyLimitMiddleware(app, max_body_size=max_body_size)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Only HTTP requests have bodies to limit; the lifespan messages pass straight through.
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        replaced = False

        async def send_in_the_apps_shape(message: Message) -> None:
            # Every message of the response passes through here on its way to the client. A 413's
            # first message (its status and headers) is answered with our whole response instead,
            # and the 413's own body, which follows, is dropped. Anything else goes out unchanged.
            nonlocal replaced
            if message["type"] == "http.response.start" and message["status"] == status.HTTP_413_CONTENT_TOO_LARGE:
                replaced = True
                response = JSONResponse(status_code=status.HTTP_413_CONTENT_TOO_LARGE, content=_CONTENT_TOO_LARGE_BODY)
                await response(scope, receive, send)
                return
            if replaced:
                return
            await send(message)

        await self.app(scope, receive, send_in_the_apps_shape)
