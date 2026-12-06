"""The one lock of SerializedConnection, and the rows it hands back.

The statement cache and the transaction state of a sqlite3 connection do
not survive two threads at once (test_sqlite_shared_connection_threads.py
shows the errors). These tests check the lock without any thread. A stand
in for the connection records, for each call it receives, whether the lock
was held at that moment. The lock is not reentrant, so a non-blocking
acquire from the same thread fails exactly when the lock is held.
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from app.infrastructure.repositories.sqlite_connection import (
    MaterializedResult,
    SerializedConnection,
)


class _SpyCursor:
    def __init__(self, spy: _Spy, fails: bool) -> None:
        self._spy = spy
        self._fails = fails
        self.rowcount = 7

    def fetchall(self) -> list[str]:
        self._spy.record("fetchall")
        if self._fails:
            raise RuntimeError("the read failed")
        return ["a", "b"]

    def close(self) -> None:
        self._spy.record("cursor.close")


class _Spy:
    def __init__(self, fail_on: str | None = None) -> None:
        self.lock: Any = None
        self.calls: list[tuple[str, bool]] = []
        self.statements: list[tuple[str, Any]] = []
        self._fail_on = fail_on

    def record(self, name: str) -> None:
        acquired = self.lock.acquire(blocking=False)
        if acquired:
            self.lock.release()
        self.calls.append((name, not acquired))

    def execute(self, sql: str, parameters: Any) -> _SpyCursor:
        self.record("execute")
        self.statements.append((sql, parameters))
        if self._fail_on == "execute":
            raise RuntimeError("the statement failed")
        return _SpyCursor(self, fails=self._fail_on == "fetchall")

    def commit(self) -> None:
        self.record("commit")

    def close(self) -> None:
        self.record("connection.close")


def _serialized(fail_on: str | None = None) -> tuple[SerializedConnection, _Spy]:
    spy = _Spy(fail_on)
    connection = SerializedConnection(cast(Any, spy))
    spy.lock = connection._lock
    return connection, spy


def _assert_the_lock_is_free(spy: _Spy) -> None:
    assert spy.lock.acquire(blocking=False)
    spy.lock.release()


def test_a_statement_and_the_read_of_its_rows_run_under_the_lock() -> None:
    connection, spy = _serialized()

    result = connection.execute("SELECT 1", ("x",))

    assert spy.calls == [
        ("execute", True),
        ("fetchall", True),
        ("cursor.close", True),
    ]
    assert spy.statements == [("SELECT 1", ("x",))]
    assert result.fetchall() == ["a", "b"]
    assert result.rowcount == 7


def test_a_statement_without_parameters_passes_an_empty_tuple() -> None:
    connection, spy = _serialized()

    connection.execute("SELECT 1")

    assert spy.statements == [("SELECT 1", ())]


def test_a_commit_runs_under_the_lock() -> None:
    connection, spy = _serialized()

    connection.commit()

    assert spy.calls == [("commit", True)]


def test_a_close_runs_under_the_lock() -> None:
    connection, spy = _serialized()

    connection.close()

    assert spy.calls == [("connection.close", True)]


def test_the_lock_is_free_after_each_call() -> None:
    connection, spy = _serialized()

    connection.execute("SELECT 1")
    connection.commit()
    connection.close()

    _assert_the_lock_is_free(spy)


def test_a_failing_statement_releases_the_lock() -> None:
    connection, spy = _serialized(fail_on="execute")

    with pytest.raises(RuntimeError):
        connection.execute("SELECT 1")

    _assert_the_lock_is_free(spy)


def test_a_failing_read_still_closes_the_cursor_and_releases_the_lock() -> None:
    connection, spy = _serialized(fail_on="fetchall")

    with pytest.raises(RuntimeError):
        connection.execute("SELECT 1")

    assert spy.calls == [
        ("execute", True),
        ("fetchall", True),
        ("cursor.close", True),
    ]
    _assert_the_lock_is_free(spy)


def _result() -> MaterializedResult:
    return MaterializedResult(cast(Any, ["a", "b", "c"]), 3)


def test_fetchone_returns_the_rows_in_order_then_none() -> None:
    result = _result()

    assert [result.fetchone() for _ in range(4)] == ["a", "b", "c", None]


def test_fetchone_on_an_empty_result_is_none() -> None:
    assert MaterializedResult([], 0).fetchone() is None


def test_fetchall_returns_every_row_once() -> None:
    result = _result()

    assert result.fetchall() == ["a", "b", "c"]
    assert result.fetchall() == []
    assert result.fetchone() is None


def test_fetchall_after_a_fetchone_returns_the_rest() -> None:
    result = _result()

    assert result.fetchone() == "a"
    assert result.fetchall() == ["b", "c"]


def test_iteration_yields_the_rows_not_yet_read_and_uses_them_up() -> None:
    result = _result()

    assert result.fetchone() == "a"
    assert list(result) == ["b", "c"]
    assert list(result) == []


def test_the_row_count_is_kept() -> None:
    assert _result().rowcount == 3
