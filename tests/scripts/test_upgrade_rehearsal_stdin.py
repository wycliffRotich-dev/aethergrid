from __future__ import annotations

import subprocess
import sys
from collections.abc import Sequence
from typing import Any

import pytest

from scripts import upgrade_rehearsal
from scripts.upgrade_rehearsal import REPO_ROOT

# What is still unread on the stdin of whoever started the rehearsal,
# such as the rest of a script fed to bash on its stdin (ADR 0134).
REST = "the rest of the calling script\n"

# A child process that runs one command through _run, the way the
# rehearsal runs every docker and git command, then reads what is left
# on its own stdin.
CHILD = """
import sys

import scripts.upgrade_rehearsal as rehearsal

result = rehearsal._run(["cat"], check=False, timeout=10)
print(repr(result.stdout))
print(repr(sys.stdin.read()))
"""


def _run_child() -> list[str]:
    done = subprocess.run(
        [sys.executable, "-c", CHILD],
        cwd=REPO_ROOT,
        input=REST,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert done.returncode == 0, done.stderr[-500:]
    return done.stdout.splitlines()


def test_a_command_the_rehearsal_runs_reads_nothing_from_its_stdin() -> None:
    command_read, _ = _run_child()

    assert command_read == repr("")


def test_the_input_of_the_caller_is_left_for_the_caller() -> None:
    _, left = _run_child()

    assert left == repr(REST)


def test_the_archive_gets_no_stdin(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_run(
        command: Sequence[str], **kwargs: Any
    ) -> subprocess.CompletedProcess[bytes]:
        seen.update(kwargs)
        return subprocess.CompletedProcess(list(command), 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", fake_run)

    upgrade_rehearsal._archive("0" * 40)

    assert seen.get("stdin") == subprocess.DEVNULL
