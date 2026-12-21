from collections.abc import AsyncIterator

import pytest

from app.base.inbound.http.csv_download import csv_download_response

# Downloading my data (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A1")

# The response every unit's export route streams its CSV in (docs/plans/17-security.md, Step 5b-1;
# Decision 72): the body is sent chunk by chunk as the rows are read, and the headers tell a
# browser or Postman to save it as a file. In base's inbound (Decision 74), beside the error-aware
# router every module's routes already use.


async def _chunks() -> AsyncIterator[str]:
    yield "organization,role\r\n"
    yield "Avengers,owner\r\n"


async def test_the_body_is_the_chunks_in_order() -> None:
    response = csv_download_response(filename="my-organizations.csv", chunks=_chunks())

    body = [chunk async for chunk in response.body_iterator]

    assert body == ["organization,role\r\n", "Avengers,owner\r\n"]


def test_it_is_csv_text_saved_as_the_named_file() -> None:
    response = csv_download_response(filename="my-organizations.csv", chunks=_chunks())

    assert response.media_type == "text/csv"
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"] == 'attachment; filename="my-organizations.csv"'


@pytest.mark.parametrize("filename", ['a".csv', "a\r\nSet-Cookie: x=1.csv", "../etc/passwd", "my file.csv", ""])
def test_a_filename_outside_the_safe_characters_is_refused(filename: str) -> None:
    # The name goes into a header, so a quote or a line break could forge another header
    # (response splitting, SEC.D3.AT.J2.A3). Names are chosen by the code, never by the caller, so
    # refusing anything but letters, digits, '.', '-' and '_' costs nothing.
    with pytest.raises(ValueError, match="filename"):
        csv_download_response(filename=filename, chunks=_chunks())
