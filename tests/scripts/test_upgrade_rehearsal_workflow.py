"""
The upgrade rehearsal workflow keeps the properties that ADR 0129 and
ADR 0135 rely on. The file is read as text, because no YAML parser is
installed, so each test pins an exact line or count.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "upgrade-rehearsal.yml"
PINNED = re.compile(r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")


def text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def test_it_runs_on_every_pull_request_to_main_without_a_path_filter() -> None:
    body = text()
    assert "  pull_request:\n    branches: [main]\n" in body
    assert "paths" not in body
    assert "pull_request_target" not in body


def test_it_runs_on_push_to_main_and_by_hand() -> None:
    body = text()
    assert "  push:\n    branches: [main]\n" in body
    assert "  workflow_dispatch: {}\n" in body


def test_it_can_only_read_the_repository() -> None:
    body = text()
    assert "\npermissions:\n  contents: read\n" in body
    assert "write" not in body


def test_it_reads_no_secret() -> None:
    assert "secrets." not in text()


def test_every_action_is_pinned_by_commit() -> None:
    uses = re.findall(r"^\s*(?:-\s+)?uses:\s*(\S+)", text(), re.MULTILINE)
    assert uses
    assert all(PINNED.match(action) for action in uses), uses


def test_the_two_jobs_have_the_names_the_ruleset_will_require() -> None:
    body = text()
    assert "\n  rehearsal-scope:\n" in body
    assert "\n  upgrade-rehearsal:\n" in body
    assert "\n  changes:\n" not in body


def test_the_rehearsal_runs_only_when_the_scope_says_so() -> None:
    assert (
        "    needs: [rehearsal-scope]\n"
        "    if: needs.rehearsal-scope.outputs.run == 'true'\n"
    ) in text()


def test_the_scope_the_release_and_the_run_use_the_tested_scripts() -> None:
    body = text()
    assert "python3 scripts/rehearsal_scope.py scope" in body
    assert "python3 scripts/rehearsal_scope.py old-release" in body
    assert 'python3 scripts/upgrade_rehearsal.py --old "$OLD" --new HEAD' in body


def test_every_job_has_a_timeout() -> None:
    assert text().count("timeout-minutes:") == 2


def test_every_shell_step_fails_on_a_broken_pipe() -> None:
    body = text()
    assert body.count("run: |") == 3
    assert body.count("set -euo pipefail") == 3


def test_history_and_tags_are_fetched_by_both_jobs() -> None:
    assert text().count("fetch-depth: 0") == 2


def test_the_diff_keeps_both_sides_of_a_rename() -> None:
    assert "git diff --name-only --no-renames" in text()
