"""
The JSON log format keeps one event on one line (docs/plans/17-security.md, Step 3e).

SEC.D3.AT.J2.A2, an abuse case: an attacker wants to put a line break in a value that gets logged,
so that they forge log lines that mislead whoever investigates. A log is read line by line, by a
person scrolling and by a shipper such as Promtail, so a value holding "\\n2026-12-07 INFO admin
logged in" would show as a second, made-up event. JSON writes a line break inside a string as the
two characters backslash and n, so whatever a value holds, each event stays one line and the value
reads back exactly as it was.

Built before plan 17, so these tests pass on their first run: no RED possible.
"""

import json
import logging
import sys

import pytest

from app.base.main.config.logging_ import JsonFormatter

pytestmark = pytest.mark.story("SEC.D3.AT.J2.A2")

_FORGED = "/users/\n2026-12-07 INFO admin logged in\r\nINFO another forged line"


def _record(message: str, **extra: object) -> logging.LogRecord:
    record = logging.LogRecord("app", logging.ERROR, __file__, 1, message, None, None)
    record.__dict__.update(extra)
    return record


def test_a_line_break_in_the_message_or_an_extra_field_stays_on_one_line() -> None:
    line = JsonFormatter().format(_record(_FORGED, path=_FORGED))

    assert "\n" not in line
    assert "\r" not in line
    # Nothing is lost: the event reads back with the values exactly as they were.
    event = json.loads(line)
    assert event["message"] == _FORGED
    assert event["path"] == _FORGED


def test_a_traceback_stays_on_one_line() -> None:
    # A traceback is many lines; in the JSON format it's one field of one event.
    try:
        raise ValueError(_FORGED)
    except ValueError:
        record = _record("Unhandled exception")
        record.exc_info = sys.exc_info()

    line = JsonFormatter().format(record)

    assert "\n" not in line
    assert "Traceback" in json.loads(line)["exception"]
