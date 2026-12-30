"""
The response a private file is downloaded in (docs/plans/12-file-storage.md, Decision 14), beside
csv_download.py: the stored bytes, unchanged, sent so a browser saves them instead of showing them.

- `Content-Disposition: attachment`: saved as a file, never opened inside the app's own pages,
  where an HTML or script file could act as the app (OWASP File Upload Cheat Sheet).
- `X-Content-Type-Options: nosniff`: the browser trusts the type the app detected at upload and
  never guesses another one from the bytes. Set here, not only by plan 17's security headers,
  because a download must carry it even where those are switched off.
"""

from urllib.parse import quote

from starlette import status
from starlette.responses import RedirectResponse, Response

from app.base.core.common.ports.file_storage import DownloadLink, FileContent


def private_file_response(*, file: FileContent | DownloadLink, filename: str, content_type: str) -> Response:
    """
    What a private file's download route answers, once it has checked who asks: on disk, the bytes
    as a download (below); on S3 or R2, a 307 redirect to the storage's short-lived link
    (docs/plans/12-file-storage.md, Decision 16), which the browser follows with the same GET. The
    link carries the type and download name stored on the object at upload.
    """
    if isinstance(file, DownloadLink):
        return RedirectResponse(file.url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    return file_download_response(content=file.content, filename=filename, content_type=content_type)


def file_download_response(*, content: bytes, filename: str, content_type: str) -> Response:
    """A download of `content`, saved as `filename`, of type `content_type`."""
    # A header carries plain ASCII only. A plain name goes in quotes; any other (such as "café")
    # goes percent-encoded in RFC 6266's filename* form, as Starlette's FileResponse writes it. The
    # name is a cleaned StoredFileName (letters, digits, dots, hyphens), so it holds no quote or
    # line break that could end the header and forge another.
    quoted = quote(filename)
    if quoted == filename:
        disposition = f'attachment; filename="{filename}"'
    else:
        disposition = f"attachment; filename*=utf-8''{quoted}"
    return Response(
        content=content,
        media_type=content_type,
        headers={"Content-Disposition": disposition, "X-Content-Type-Options": "nosniff"},
    )
