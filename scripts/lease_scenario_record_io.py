"""
Reading the result file of a run, for the record command (ADR 0114, slice 5).

The file is outside input. It is opened without blocking and without following
a link, its type is checked on the open descriptor, it is read up to a cap, and
it is parsed so that a repeated key, a number that is not a number and a nesting
that is too deep are all refused. No message holds the path or any text of the
file.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from scripts.lease_scenario_files import (
    FileTooLargeError,
    NotRegularFileError,
    read_capped,
    refuse_repeated_key,
)

# A passing result is a few thousand bytes. The cap is a multiple of that size,
# pinned by a test that runs a real scenario, so it follows the result.
MAX_RESULT_BYTES = 16384

# A passing result is a few levels deep. The limit is a multiple of that depth,
# pinned by a test that runs a real scenario. It is counted here and not left
# to the parser, whose recursion limit differs between Python versions.
MAX_NESTING = 8


class ResultFileError(Exception):
    """The result file cannot be used. The message is fixed text."""


def _refuse_constant(_name: str) -> Any:
    raise ValueError("a constant that is not a number")


def _read_bytes(path: Path) -> bytes:
    try:
        return read_capped(path, MAX_RESULT_BYTES)
    except NotRegularFileError:
        raise ResultFileError("the result file is not a regular file") from None
    except FileTooLargeError:
        raise ResultFileError("the result file is too large") from None
    except OSError:
        raise ResultFileError("the result file cannot be read") from None


def _check_nesting(text: str) -> None:
    # Brackets inside a string are not nesting. A backslash escapes the one
    # character after it, so an escaped backslash does not escape a quote.
    depth = 0
    in_string = False
    escaped = False
    for character in text:
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
        elif character == '"':
            in_string = True
        elif character in "[{":
            depth += 1
            if depth > MAX_NESTING:
                raise ResultFileError("the result file is nested too deeply")
        elif character in "]}":
            depth = max(depth - 1, 0)


def read_result_file(path: Path) -> dict[str, Any]:
    raw = _read_bytes(path)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise ResultFileError("the result file is not UTF-8") from None
    _check_nesting(text)
    try:
        parsed = json.loads(
            text,
            parse_constant=_refuse_constant,
            object_pairs_hook=refuse_repeated_key,
        )
    except ValueError:
        raise ResultFileError("the result file is not JSON") from None
    if not isinstance(parsed, dict):
        raise ResultFileError("the result file is not an object")
    return parsed
