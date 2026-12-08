"""
The key file is read the way the other files of the driver are read (ADR 0114): opened
without blocking and without following a link, checked on the open descriptor, and capped.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

import pytest

from app.domain.entities.api_key import ApiKey
from app.domain.value_objects.tenant_id import TenantId
from scripts import lease_scenario_io
from scripts.lease_scenario_io import KeyFileError, read_key_file


def _key_file(tmp_path: Path, content: bytes, mode: int = 0o600) -> Path:
    path = tmp_path / "key"
    path.write_bytes(content)
    os.chmod(path, mode)
    return path


def _issued_key() -> str:
    _, raw_key = ApiKey.issue(label="pin", tenant_id=TenantId.new())
    return raw_key


def test_a_link_to_a_key_file_is_refused(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.write_bytes(b"s3cret\n")
    os.chmod(target, 0o600)
    link = tmp_path / "key"
    link.symlink_to(target)

    with pytest.raises(KeyFileError) as raised:
        read_key_file(link)

    assert "s3cret" not in str(raised.value)


def test_a_fifo_is_refused_without_blocking(tmp_path: Path) -> None:
    fifo = tmp_path / "key"
    os.mkfifo(fifo, 0o600)
    writer = os.open(fifo, os.O_RDWR)
    outcome: list[object] = []

    def attempt() -> None:
        try:
            outcome.append(read_key_file(fifo))
        except KeyFileError as error:
            outcome.append(error)

    thread = threading.Thread(target=attempt, daemon=True)
    thread.start()
    thread.join(timeout=2)
    blocked = thread.is_alive()
    os.close(writer)
    thread.join(timeout=2)

    assert not blocked, "read_key_file did not return for a fifo"
    assert len(outcome) == 1
    assert isinstance(outcome[0], KeyFileError)


def test_a_key_file_far_over_the_cap_is_refused(tmp_path: Path) -> None:
    path = _key_file(tmp_path, b"a" * 1_048_576)

    with pytest.raises(KeyFileError) as raised:
        read_key_file(path)

    assert "aaaa" not in str(raised.value)


def test_a_key_file_of_exactly_the_cap_is_read(tmp_path: Path) -> None:
    cap = lease_scenario_io.MAX_KEY_BYTES
    path = _key_file(tmp_path, b"k" * (cap - 1) + b"\n")

    assert read_key_file(path) == "k" * (cap - 1)


def test_a_key_file_one_byte_over_the_cap_is_refused(tmp_path: Path) -> None:
    cap = lease_scenario_io.MAX_KEY_BYTES
    path = _key_file(tmp_path, b"k" * cap + b"\n")

    with pytest.raises(KeyFileError) as raised:
        read_key_file(path)

    assert "kkkk" not in str(raised.value)


def test_the_cap_is_two_to_eight_times_the_file_of_an_issued_key(tmp_path: Path) -> None:
    path = _key_file(tmp_path, (_issued_key() + "\n").encode("ascii"))
    size = path.stat().st_size

    assert 2 * size <= lease_scenario_io.MAX_KEY_BYTES <= 8 * size


def test_an_issued_key_is_read_back_whole(tmp_path: Path) -> None:
    raw_key = _issued_key()
    path = _key_file(tmp_path, (raw_key + "\n").encode("ascii"))

    assert read_key_file(path) == raw_key


def test_an_open_that_fails_is_refused_without_its_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _key_file(tmp_path, b"abc\n")

    def refuse(*arguments: object, **options: object) -> int:
        raise PermissionError("s3cret is in this message")

    monkeypatch.setattr(os, "open", refuse)

    with pytest.raises(KeyFileError) as raised:
        read_key_file(path)

    assert "s3cret" not in str(raised.value)


def test_a_fifo_with_no_writer_is_refused_without_blocking(tmp_path: Path) -> None:
    fifo = tmp_path / "key"
    os.mkfifo(fifo, 0o600)
    outcome: list[object] = []

    def attempt() -> None:
        try:
            outcome.append(read_key_file(fifo))
        except KeyFileError as error:
            outcome.append(error)

    thread = threading.Thread(target=attempt, daemon=True)
    thread.start()
    thread.join(timeout=2)
    blocked = thread.is_alive()
    if blocked:
        os.close(os.open(fifo, os.O_RDWR))
        thread.join(timeout=2)

    assert not blocked, "read_key_file did not return for a fifo with no writer"
    assert len(outcome) == 1
    assert isinstance(outcome[0], KeyFileError)


def test_a_key_file_over_the_cap_says_it_is_too_large(tmp_path: Path) -> None:
    path = _key_file(tmp_path, b"k" * (lease_scenario_io.MAX_KEY_BYTES + 1))

    with pytest.raises(KeyFileError) as raised:
        read_key_file(path)

    assert str(raised.value) == "the key file is too large"


def test_a_key_path_that_is_not_a_regular_file_says_so(tmp_path: Path) -> None:
    with pytest.raises(KeyFileError) as raised:
        read_key_file(tmp_path)

    assert str(raised.value) == "the key file is not a regular file"
