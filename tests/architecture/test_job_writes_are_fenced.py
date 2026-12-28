from __future__ import annotations

import ast
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app"

# A receiver named like a job repository: jobs, job_repository,
# _job_repository, job_repo.
_JOB_REPOSITORY = re.compile(r"^_?jobs?(_repo(sitory)?)?$")

# The unconditional job writes still in the code (ADR 0130). Every other
# job write goes through save_if_unchanged. Each entry names the slice of
# ADR 0130 that fences it. Creating a job is the one write with nothing
# read before it, so it stays.
ALLOWED = {
    # Creation: nothing is read before it.
    "app/application/services/create_job_service.py": 1,
    # persist_job_started (slice 2) and reclaim_job (slice 3).
    "app/application/services/job_execution_support.py": 2,
    # The outcome write (slice 5).
    "app/application/services/report_job_outcome_service.py": 1,
    # The retry write (slice 4).
    "app/application/services/retry_job_service.py": 1,
    # The worker's outcome write (slice 5).
    "app/application/workers/worker_execution_loop.py": 1,
}


def _receiver_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return None


def _unfenced_job_writes() -> Counter[str]:
    found: Counter[str] = Counter()
    for path in sorted(APP.rglob("*.py")):
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "save"
            ):
                name = _receiver_name(node.func.value)
                if name is not None and _JOB_REPOSITORY.match(name):
                    found[path.relative_to(ROOT).as_posix()] += 1
    return found


def test_every_job_write_outside_the_listed_ones_is_fenced() -> None:
    """
    ADR 0130: a job is stored only if it is still in the state its writer
    read. A new unconditional job write fails this test, and so does
    fencing a listed one without taking it off the list, so the list
    always shows exactly which writes are left.
    """
    assert dict(_unfenced_job_writes()) == ALLOWED
