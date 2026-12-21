from fastapi_error_map import StructuredErrorResponse, Translator, structured
from starlette import status
from starlette.requests import Request
from starlette.responses import JSONResponse


def internal_server_error(exc: Exception) -> StructuredErrorResponse:
    translate: Translator[StructuredErrorResponse] = structured()(status.HTTP_500_INTERNAL_SERVER_ERROR)
    return translate(exc)


async def internal_server_error_response(request: Request, exc: Exception) -> JSONResponse:
    """
    The one 500 response for an error nothing else handled: a fixed JSON message, with no exception
    text, class or trace (docs/plans/17-security.md, Step 3b; SEC.D3.AT.J1.A2).

    Used by the private app's GlobalExceptionMiddleware and as the public API's catch-all
    exception handler, so both apps answer a crash with exactly the same body: the private and
    public APIs keep perfect parity in their JSON responses (the human maintainer, 2026-12-07).
    `request` is unused, but it's the signature Starlette calls an exception handler with.
    """
    return JSONResponse(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, content=internal_server_error(exc))
