from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator, Sequence
from typing import Any


class MaterializedResult:
    """
    The rows and the affected-row count of one statement, read in
    full while the connection lock was held. It offers the part of
    the cursor interface the repositories use, and it holds no
    reference to the connection, so reading it needs no lock.
    """

    def __init__(self, rows: list[sqlite3.Row], rowcount: int) -> None:
        self._rows = rows
        self._position = 0
        self.rowcount = rowcount

    def fetchone(self) -> sqlite3.Row | None:
        if self._position >= len(self._rows):
            return None
        row = self._rows[self._position]
        self._position += 1
        return row

    def fetchall(self) -> list[sqlite3.Row]:
        remaining = self._rows[self._position :]
        self._position = len(self._rows)
        return remaining

    def __iter__(self) -> Iterator[sqlite3.Row]:
        return iter(self.fetchall())


class SerializedConnection:
    """
    One SQLite connection that any number of threads may use.

    The sqlite3 module keeps a statement cache and the transaction
    state on the connection, and neither survives two threads at
    once: the cluster tick thread (ADR 0032), the request thread
    pool and the event loop all reach the one connection the sqlite
    backend shares between the job, node and event repositories.
    Every call here holds one lock for its whole duration. execute
    reads all rows and closes its cursor before the lock is
    released, so no cursor outlives the call that made it.
    """

    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection
        self._lock = threading.Lock()

    def execute(
        self,
        sql: str,
        parameters: Sequence[Any] = (),
    ) -> MaterializedResult:
        with self._lock:
            cursor = self._connection.execute(sql, parameters)
            try:
                rows = cursor.fetchall()
                return MaterializedResult(rows, cursor.rowcount)
            finally:
                cursor.close()

    def commit(self) -> None:
        with self._lock:
            self._connection.commit()

    def close(self) -> None:
        with self._lock:
            self._connection.close()


def create_connection(db_path: str) -> SerializedConnection:
    """
    Create a SQLite connection for the repository layer.

    check_same_thread=False lets the connection be used from the
    event loop, the request thread pool and the tick thread. The
    returned SerializedConnection is what makes that safe: it
    serializes every statement, commit and close.
    """
    connection = sqlite3.connect(
        db_path,
        check_same_thread=False,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON;")
    return SerializedConnection(connection)
