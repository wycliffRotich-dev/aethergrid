"""
Reading a small file that is outside input (ADR 0114, slice 5).

The file is opened without blocking and without following a link, its type is
checked on the open descriptor, and no more than the cap and one byte is read.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import Any


class NotRegularFileError(Exception):
    """The path opens as something other than a regular file."""


class FileTooLargeError(Exception):
    """The file holds more bytes than its cap."""


class UnsafeModeError(Exception):
    """The file has a permission bit set that was forbidden."""


def read_capped(path: Path, cap: int, *, forbidden_mode: int = 0) -> bytes:
    """
    The bytes of the file, at most cap. A file with any bit of forbidden_mode set
    is refused on the open descriptor, before a byte is read.
    """
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        status = os.fstat(descriptor)
        if not stat.S_ISREG(status.st_mode):
            raise NotRegularFileError
        if status.st_mode & forbidden_mode:
            raise UnsafeModeError
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            raw = handle.read(cap + 1)
    finally:
        os.close(descriptor)
    if len(raw) > cap:
        raise FileTooLargeError
    return raw


def refuse_repeated_key(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise ValueError("a repeated key")
    return dict(pairs)
