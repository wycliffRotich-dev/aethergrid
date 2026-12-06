"""The guard that keeps the SQLite test run away from a real database file.

The reset fixture of tests/presentation deletes every row of the jobs,
nodes and events tables. NEUROMESH_DB_PATH defaults to neuromesh.db, so
without this guard a forgotten variable would empty a real local file.
The Postgres run has the same guard in tests/conftest.py. The first two
tests call the helper. The last two start a pytest process and show that
tests/conftest.py applies it before the application is imported.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.support.sqlite_test_database import require_sqlite_test_database

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "path",
    [
        ":memory:",
        "/tmp/probe_test.db",
        "relative/scenario_test.db",
    ],
)
def test_a_test_database_path_is_accepted(path: str) -> None:
    require_sqlite_test_database(path)


@pytest.mark.parametrize(
    "path",
    [
        "neuromesh.db",
        "/data/neuromesh.db",
        "/tmp/probe_test.db.bak",
        "/tmp/probe_test",
        "/tmp/test.db",
        "_test.db",
        "",
    ],
)
def test_any_other_path_is_refused(path: str) -> None:
    with pytest.raises(pytest.UsageError):
        require_sqlite_test_database(path)


def _collect(db_path: str | None) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "NEUROMESH_DB_PATH"}
    env["NEUROMESH_STORAGE_BACKEND"] = "sqlite"
    if db_path is not None:
        env["NEUROMESH_DB_PATH"] = db_path
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
            "tests/support/test_sqlite_test_database.py",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "db_path",
    [
        pytest.param(None, id="path not set, so the default neuromesh.db"),
        pytest.param("/tmp/aethergrid_real.db", id="a file that is not a test file"),
    ],
)
def test_the_sqlite_run_is_refused_before_the_app_is_imported(
    db_path: str | None,
) -> None:
    result = _collect(db_path)

    assert result.returncode != 0
    assert "_test.db" in result.stdout + result.stderr


def test_the_sqlite_run_starts_on_a_test_file() -> None:
    result = _collect("/tmp/aethergrid_guard_test.db")

    assert result.returncode == 0, result.stdout + result.stderr
