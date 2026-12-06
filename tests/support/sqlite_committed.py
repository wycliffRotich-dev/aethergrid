from __future__ import annotations

import os
import sqlite3
from typing import Any


def sqlite_file_path() -> str | None:
    """
    The file the sqlite backend writes to in this run, or None when the run
    is on another backend or on an in-memory database, which a second
    connection cannot see.
    """
    if os.getenv("NEUROMESH_STORAGE_BACKEND", "memory").lower() != "sqlite":
        return None
    path = os.environ.get("NEUROMESH_DB_PATH", "")
    if path in ("", ":memory:"):
        return None
    return path


def committed_rows(path: str, sql: str, parameters: tuple[Any, ...] = ()) -> list[Any]:
    """
    Read through a second connection. It sees only what the connection of
    the application has committed, so a write that was never committed is
    missing from what it returns.
    """
    reader = sqlite3.connect(path)
    try:
        return reader.execute(sql, parameters).fetchall()
    finally:
        reader.close()
