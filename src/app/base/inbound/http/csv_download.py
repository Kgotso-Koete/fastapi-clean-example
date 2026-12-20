"""
The response every unit's export route streams its CSV in (docs/plans/17-security.md, Step 5b-1;
Decision 72; SEC.D5.US.J1.A1).

The body is sent chunk by chunk as the rows are read, like nginx passing a large file through
without buffering it, and `Content-Disposition: attachment` tells a browser or Postman to save it
as a file instead of showing it.

In base's inbound (Decision 74), beside the error-aware router every module's routes already use:
it builds an HTTP response, so only routes need it.
"""

import re
from collections.abc import AsyncIterator

from starlette.responses import StreamingResponse

# Letters, digits, '.', '-' and '_' only. The name goes into a header, where a quote or a line
# break could end it and forge another header (response splitting, SEC.D3.AT.J2.A3).
_SAFE_FILENAME = re.compile(r"[A-Za-z0-9._-]+")


def csv_download_response(*, filename: str, chunks: AsyncIterator[str]) -> StreamingResponse:
    """A CSV download named `filename`, streamed from `chunks` (csv_text_chunks)."""
    # ".." is refused too: a name is never a path, even one a client only uses to save the file.
    if not _SAFE_FILENAME.fullmatch(filename) or ".." in filename:
        msg = f"Unsafe CSV filename: {filename!r}. Use letters, digits, '.', '-' and '_' only."
        raise ValueError(msg)
    return StreamingResponse(
        chunks,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
