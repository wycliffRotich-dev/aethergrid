"""ADR 0114, slice 5, rule 8: the second key needs no new code.

scripts/issue_api_key.py already takes --scope runs:record. The script runs as
a real subprocess on the memory backend, so each test sees what an operator
sees: the scope set the script reports for the key it issued.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from app.domain.value_objects.api_key_scope import RUNS_RECORD

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "issue_api_key.py"


def _issue(*args: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("NEUROMESH_")}
    env["NEUROMESH_STORAGE_BACKEND"] = "memory"
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        env=env,
        cwd=ROOT,
        timeout=60,
        check=False,
    )


def _scopes_lines(result: subprocess.CompletedProcess[str]) -> list[str]:
    return [line for line in result.stdout.splitlines() if line.startswith("Scopes:")]


def test_the_recording_key_is_issued_with_the_record_scope_and_no_other() -> None:
    result = _issue("recorder", "--scope", RUNS_RECORD)

    assert result.returncode == 0, result.stderr
    assert _scopes_lines(result) == [f"Scopes: {RUNS_RECORD}"]


def test_the_key_that_plays_a_run_is_issued_with_no_scope() -> None:
    result = _issue("runner")

    assert result.returncode == 0, result.stderr
    assert _scopes_lines(result) == ["Scopes: none"]
