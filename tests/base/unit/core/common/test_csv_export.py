import uuid
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime

import pytest

from app.base.core.common.csv_export import csv_text, csv_text_chunks

# Downloading my data (docs/plans/user-stories/17-security-user-stories.md).
pytestmark = pytest.mark.story("SEC.D5.US.J1.A1")

# The CSV every unit's data export is written as (docs/plans/17-security.md, Step 5b-1; Decision
# 72): a header line, then the rows, one page at a time, so a big export is never held whole in
# memory. RFC 4180's format (comma-separated, double quotes around a cell that needs them, CRLF line
# ends), which spreadsheets and every CSV library read. In base's core/common (Decision 74), so
# every unit's routes, queries and handlers may import it.

_HEADER = ("organization", "role", "joined_at")


async def _pages(*pages: Sequence[Sequence[object]]) -> AsyncIterator[Sequence[Sequence[object]]]:
    """Stands in for a reader handing over its rows one page at a time."""
    for page in pages:
        yield page


async def _collect(chunks: AsyncIterator[str]) -> list[str]:
    return [chunk async for chunk in chunks]


async def test_the_header_comes_first_then_one_chunk_per_page() -> None:
    chunks = await _collect(
        csv_text_chunks(_HEADER, _pages([("Avengers", "owner", None)], [("X-Men", "member", None)])),
    )

    assert chunks == [
        "organization,role,joined_at\r\n",
        "Avengers,owner,\r\n",
        "X-Men,member,\r\n",
    ]


async def test_no_rows_still_gives_the_header() -> None:
    # An empty export is a file with just its column names, so a spreadsheet still opens it.
    assert await csv_text(_HEADER, _pages()) == "organization,role,joined_at\r\n"


async def test_dates_are_iso_8601_ids_are_text_and_none_is_empty() -> None:
    joined_at = datetime(2026, 6, 1, 12, 30, tzinfo=UTC)
    organization_id = uuid.UUID("a0000000-0000-0000-0000-000000000001")

    text = await csv_text(("id", "joined_at", "left_at"), _pages([(organization_id, joined_at, None)]))

    assert text.splitlines()[1] == "a0000000-0000-0000-0000-000000000001,2026-06-01T12:30:00+00:00,"


async def test_a_cell_holding_a_comma_a_quote_or_a_line_break_is_quoted() -> None:
    text = await csv_text(("description",), _pages([("Earth's, mightiest",), ('The "best"',), ("two\nlines",)]))

    # RFC 4180: such a cell is wrapped in double quotes, and a quote inside it is doubled.
    assert text == 'description\r\n"Earth\'s, mightiest"\r\n"The ""best"""\r\n"two\nlines"\r\n'


@pytest.mark.parametrize("dangerous", ["=1+1", "+1", "-1", "@SUM(A1)", "\tcmd", "\rcmd"])
async def test_a_cell_a_spreadsheet_would_run_as_a_formula_starts_with_a_quote(dangerous: str) -> None:
    # CSV injection (OWASP, https://owasp.org/www-community/attacks/CSV_Injection): someone puts
    # =HYPERLINK(...) in an organization's description, and whoever opens the export in a
    # spreadsheet runs it. A leading ' makes the spreadsheet show the cell as text instead.
    text = await csv_text(("description",), _pages([(dangerous,)]))

    first_cell = text.split("\r\n")[1].strip('"')
    assert first_cell == f"'{dangerous}"


async def test_an_ordinary_cell_is_left_exactly_as_it_was() -> None:
    text = await csv_text(("name",), _pages([("peter-parker",), ("A-Team",)]))

    # Only a dangerous first character is escaped; one later in the text is harmless.
    assert text == "name\r\npeter-parker\r\nA-Team\r\n"


async def test_csv_text_is_every_chunk_joined() -> None:
    pages = ([("Avengers", "owner", None)], [("X-Men", "member", None)])

    chunks = await _collect(csv_text_chunks(_HEADER, _pages(*pages)))
    text = await csv_text(_HEADER, _pages(*pages))

    # The email attachment gets the same bytes the download would.
    assert text == "".join(chunks)
