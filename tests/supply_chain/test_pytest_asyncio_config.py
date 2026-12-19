"""
pytest must start with PytestDeprecationWarning as an error (ADR 0121).

pytest-asyncio warns at configure time when the default loop scope of
async fixtures is unset, and has announced that the default will change.
The test starts pytest the way CI does, with that warning promoted to an
error, and expects it to start cleanly.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "tests/supply_chain/test_workflow_pins.py"


def test_pytest_starts_with_deprecation_warnings_as_errors() -> None:
    result = subprocess.run(
        [
            sys.executable, "-m", "pytest", "--collect-only", "-q",
            "-p", "no:cacheprovider",
            "-W", "error::pytest.PytestDeprecationWarning",
            TARGET,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
