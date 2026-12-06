from __future__ import annotations

import pytest

IN_MEMORY = ":memory:"
TEST_FILE_SUFFIX = "_test.db"


def require_sqlite_test_database(path: str) -> None:
    """
    Refuse a SQLite path that could be a real database (ADR 0114).

    The reset fixture of tests/presentation deletes every row of the
    jobs, nodes and events tables, and NEUROMESH_DB_PATH defaults to
    neuromesh.db. The run is allowed on an in-memory database or on a
    file whose name ends in _test.db, as the Postgres run is allowed
    only on a database whose name ends in _test.
    """
    if path == IN_MEMORY:
        return
    if path.endswith(TEST_FILE_SUFFIX) and path != TEST_FILE_SUFFIX:
        return
    raise pytest.UsageError(
        f"NEUROMESH_DB_PATH must be {IN_MEMORY} or a file whose name "
        f"ends in {TEST_FILE_SUFFIX}, got {path!r}. Refusing to run."
    )
