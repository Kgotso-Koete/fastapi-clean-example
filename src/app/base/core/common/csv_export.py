"""
The CSV every unit's data export is written as (docs/plans/17-security.md, Step 5b-1; Decision 72;
SEC.D5.US.J1.A1, POPIA s23).

Each unit reads its user's rows one page at a time and hands them here; this turns them into CSV
text, one chunk per page, so a big export is never held whole in memory. The same text is either
streamed in a response (csv_download_response) or joined and emailed as an attachment (csv_text).

Domain-free plain functions, called directly rather than through a port, so they live in base's
core/common (Decision 74): every unit's routes, queries, commands and event handlers may import
core/common, and the emailed export's handler can't import anything in inbound.
"""

import csv
import io
from collections.abc import AsyncIterable, AsyncIterator, Sequence
from datetime import datetime

# What a spreadsheet reads as the start of a formula (OWASP, CSV Injection:
# https://owasp.org/www-community/attacks/CSV_Injection). A cell that starts with one of these
# gets a leading ', so the spreadsheet shows it as text instead of running it.
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def _cell(value: object) -> str:
    """One value as the text of its cell."""
    if value is None:
        # Empty, not "None": a spreadsheet shows a blank cell.
        return ""
    # ISO 8601 with its UTC offset, which every spreadsheet and library parses.
    text = value.isoformat() if isinstance(value, datetime) else str(value)
    if text.startswith(_FORMULA_STARTS):
        return f"'{text}"
    return text


def _lines(rows: Sequence[Sequence[object]]) -> str:
    """Rows as RFC 4180 CSV text: commas, double quotes only where needed, CRLF line ends."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerows([_cell(value) for value in row] for row in rows)
    return buffer.getvalue()


async def csv_text_chunks(
    header: Sequence[str],
    pages: AsyncIterable[Sequence[Sequence[object]]],
) -> AsyncIterator[str]:
    """The header line, then one chunk of CSV text per page of rows, as each page arrives."""
    yield _lines([header])
    async for page in pages:
        yield _lines(page)


async def csv_text(header: Sequence[str], pages: AsyncIterable[Sequence[Sequence[object]]]) -> str:
    """The whole CSV as one text, for an email attachment: the same text the download streams."""
    return "".join([chunk async for chunk in csv_text_chunks(header, pages)])
