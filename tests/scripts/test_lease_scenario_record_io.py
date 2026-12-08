"""ADR 0114, slice 5, rule 2: reading the result file of a run.

The file is outside input. It may be missing, a directory, a named pipe that
holds the command forever, a link to something else, larger than any result,
or text that a parser turns into a crash.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

import pytest

from scripts.lease_scenario_record_io import (
    MAX_NESTING,
    MAX_RESULT_BYTES,
    ResultFileError,
    read_result_file,
)

JOIN_SECONDS = 5.0


def _write(path: Path, content: bytes) -> Path:
    path.write_bytes(content)
    return path


def _object_of_size(size: int) -> bytes:
    head = b'{"k": "'
    tail = b'"}'
    filler = size - len(head) - len(tail)
    assert filler >= 0
    return head + b"x" * filler + tail


def _read_in_a_thread(path: Path) -> tuple[bool, object]:
    # A reader that blocks on a pipe fails this test, and does not stop the suite.
    outcome: dict[str, object] = {}

    def target() -> None:
        try:
            outcome["value"] = read_result_file(path)
        except ResultFileError as error:
            outcome["error"] = error

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(JOIN_SECONDS)
    return thread.is_alive(), outcome.get("error")


def test_a_file_that_holds_a_json_object_is_read(tmp_path: Path) -> None:
    path = _write(tmp_path / "result.json", b'{"ok": true, "steps": []}')

    assert read_result_file(path) == {"ok": True, "steps": []}


def test_a_file_of_exactly_the_cap_is_read(tmp_path: Path) -> None:
    path = _write(tmp_path / "result.json", _object_of_size(MAX_RESULT_BYTES))

    assert isinstance(read_result_file(path), dict)


def test_a_file_one_byte_over_the_cap_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path / "result.json", _object_of_size(MAX_RESULT_BYTES + 1))

    with pytest.raises(ResultFileError, match="too large"):
        read_result_file(path)


def test_a_missing_file_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ResultFileError, match="cannot be read"):
        read_result_file(tmp_path / "missing.json")


def test_a_directory_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ResultFileError, match="not a regular file"):
        read_result_file(tmp_path)


def test_a_named_pipe_with_no_writer_is_refused_without_blocking(tmp_path: Path) -> None:
    fifo = tmp_path / "result.fifo"
    os.mkfifo(fifo)

    blocked, error = _read_in_a_thread(fifo)

    assert not blocked
    assert isinstance(error, ResultFileError)
    assert "not a regular file" in str(error)


def test_a_named_pipe_with_a_writer_that_never_writes_is_refused_without_blocking(
    tmp_path: Path,
) -> None:
    fifo = tmp_path / "result.fifo"
    os.mkfifo(fifo)
    writer = os.open(fifo, os.O_RDWR)
    try:
        blocked, error = _read_in_a_thread(fifo)
    finally:
        os.close(writer)

    assert not blocked
    assert isinstance(error, ResultFileError)


def test_a_link_to_a_valid_file_is_refused(tmp_path: Path) -> None:
    target = _write(tmp_path / "real.json", b"{}")
    link = tmp_path / "link.json"
    link.symlink_to(target)

    with pytest.raises(ResultFileError, match="cannot be read"):
        read_result_file(link)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        pytest.param(b"\xff\xfe{}", "not UTF-8", id="bytes that are not UTF-8"),
        pytest.param(b"{not json", "not JSON", id="text that is not JSON"),
        pytest.param(b"", "not JSON", id="an empty file"),
        pytest.param(b'{"k": NaN}', "not JSON", id="NaN"),
        pytest.param(b'{"k": Infinity}', "not JSON", id="Infinity"),
        pytest.param(b'{"k": -Infinity}', "not JSON", id="minus Infinity"),
        pytest.param(b'{"k": 1, "k": 2}', "not JSON", id="a repeated key"),
        pytest.param(b'{"a": {"k": 1, "k": 2}}', "not JSON", id="a repeated key inside"),
        pytest.param(b"[]", "not an object", id="an array"),
        pytest.param(b'"text"', "not an object", id="a string"),
        pytest.param(b"null", "not an object", id="null"),
    ],
)
def test_a_file_that_is_not_one_json_object_is_refused(
    tmp_path: Path, content: bytes, message: str
) -> None:
    path = _write(tmp_path / "result.json", content)

    with pytest.raises(ResultFileError, match=message):
        read_result_file(path)


def _nested(depth: int) -> bytes:
    # An object whose nesting is the given depth. The top object is one level.
    return b'{"k": ' + b"[" * (depth - 1) + b"]" * (depth - 1) + b"}"


def test_a_nesting_of_exactly_the_limit_is_read(tmp_path: Path) -> None:
    path = _write(tmp_path / "result.json", _nested(MAX_NESTING))

    assert "k" in read_result_file(path)


def test_a_nesting_one_level_past_the_limit_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path / "result.json", _nested(MAX_NESTING + 1))

    with pytest.raises(ResultFileError, match="nested too deeply"):
        read_result_file(path)


def test_the_deepest_nesting_that_fits_the_cap_is_refused_by_the_limit(tmp_path: Path) -> None:
    # The same answer on every interpreter. The limit never leaves it to the
    # recursion limit of the parser, which differs between versions.
    content = _nested((MAX_RESULT_BYTES - 7) // 2)
    assert len(content) <= MAX_RESULT_BYTES
    path = _write(tmp_path / "result.json", content)

    with pytest.raises(ResultFileError, match="nested too deeply"):
        read_result_file(path)


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b'{"k": "' + b"[" * (MAX_NESTING * 4) + b'"}', id="in a plain string"),
        pytest.param(
            b'{"k": "\\"' + b"[" * (MAX_NESTING * 4) + b'"}', id="after an escaped quote"
        ),
    ],
)
def test_brackets_inside_a_string_are_not_nesting(tmp_path: Path, content: bytes) -> None:
    path = _write(tmp_path / "result.json", content)

    assert "k" in read_result_file(path)


def test_a_string_that_ends_in_an_escaped_backslash_is_closed(tmp_path: Path) -> None:
    # The string is one backslash, so it ends at the next quote and the
    # brackets after it are nesting.
    content = (
        b'{"k": "\\\\", "j": ' + b"[" * MAX_NESTING + b"]" * MAX_NESTING + b"}"
    )
    path = _write(tmp_path / "result.json", content)

    with pytest.raises(ResultFileError, match="nested too deeply"):
        read_result_file(path)


def test_no_message_holds_what_the_file_held(tmp_path: Path) -> None:
    canary = "canary-5d21c7"
    path = _write(tmp_path / "result.json", f'{{"k": 1, "k": "{canary}"}}'.encode())

    with pytest.raises(ResultFileError) as refused:
        read_result_file(path)

    assert canary not in str(refused.value)
    assert str(tmp_path) not in str(refused.value)
