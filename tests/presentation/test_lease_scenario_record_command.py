"""ADR 0114, slice 5, rules 2 and 6: a real run, saved, is recorded by the command.

The size of a passing result is measured from a run through the real routes,
so the cap follows the result when a step gains a field. A typed byte count
would go stale. The last test saves a run as redirection of its output would
and records it twice through the command, over the real routes.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.domain.value_objects.api_key_scope import RUNS_RECORD
from app.domain.value_objects.job_id import JobId
from app.presentation import dependencies
from app.presentation.api import app
from app.presentation.auth import require_api_key
from scripts.lease_scenario import Get, Post, RunResult, run_scenario
from scripts.lease_scenario_cli import EXIT_OK, main
from scripts.lease_scenario_io import result_to_json
from scripts.lease_scenario_record_io import (
    MAX_NESTING,
    MAX_RESULT_BYTES,
    read_result_file,
)
from tests.support.api_keys import make_api_key
from tests.support.lease_scenario import (
    World,
    build_cluster,
    get_of,
    make_client,
    post_of,
    silence_node_b,
)

LOWEST_MULTIPLE = 2
HIGHEST_MULTIPLE = 8
BASE = "http://127.0.0.1:8000"
KEY = "drift-test-key"


def _passing_run() -> RunResult:
    test_client = make_client()
    cluster = build_cluster(test_client)
    silence_node_b(cluster)
    world = World(shift_history=True)
    result = run_scenario(
        post_of(test_client),
        get_of(test_client),
        cluster,
        sleep=world.sleep,
        now=world.now,
    )
    assert result.ok is True
    return result


def test_the_cap_is_between_two_and_eight_times_a_passing_result() -> None:
    size = len(result_to_json(_passing_run()).encode("utf-8"))

    assert LOWEST_MULTIPLE * size <= MAX_RESULT_BYTES, (
        f"the cap {MAX_RESULT_BYTES} is below {LOWEST_MULTIPLE} times the {size} bytes "
        "of a passing result"
    )
    assert MAX_RESULT_BYTES <= HIGHEST_MULTIPLE * size, (
        f"the cap {MAX_RESULT_BYTES} is above {HIGHEST_MULTIPLE} times the {size} bytes "
        "of a passing result"
    )


def test_a_passing_result_is_read_back_whole(tmp_path: Path) -> None:
    text = result_to_json(_passing_run())
    saved = tmp_path / "result.json"
    saved.write_text(text)

    assert read_result_file(saved) == json.loads(text)


def _depth(value: object) -> int:
    if isinstance(value, dict):
        return 1 + max((_depth(item) for item in value.values()), default=0)
    if isinstance(value, list):
        return 1 + max((_depth(item) for item in value), default=0)
    return 0


def test_the_nesting_limit_is_between_one_and_two_times_a_passing_result() -> None:
    depth = _depth(json.loads(result_to_json(_passing_run())))

    assert depth <= MAX_NESTING, (
        f"the limit {MAX_NESTING} is below the depth {depth} of a passing result"
    )
    assert MAX_NESTING <= 2 * depth, (
        f"the limit {MAX_NESTING} is above 2 times the depth {depth} of a passing result"
    )


def test_a_saved_run_is_recorded_by_the_command_and_a_repeat_is_already_recorded(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    result = _passing_run()
    saved = tmp_path / "result.json"
    saved.write_text(result_to_json(result) + "\n")
    key_file = tmp_path / "key"
    key_file.write_text(KEY + "\n")
    os.chmod(key_file, 0o600)
    caller, _ = make_api_key(label="recorder", scopes=frozenset({RUNS_RECORD}))
    app.dependency_overrides[require_api_key] = lambda: caller
    recorder = TestClient(app)
    connections: list[tuple[str, str]] = []

    def transport(base_url: str, key: str) -> tuple[Post, Get]:
        connections.append((base_url, key))
        return post_of(recorder), get_of(recorder)

    args = [
        "record",
        "--base-url", BASE,
        "--key-file", str(key_file),
        "--result-file", str(saved),
    ]

    first = main(args, transport=transport)
    first_printed = capsys.readouterr()
    repeat = main(args, transport=transport)
    repeat_printed = capsys.readouterr()

    assert first == EXIT_OK
    assert repeat == EXIT_OK
    assert (first_printed.out, first_printed.err) == ("the run is recorded\n", "")
    assert (repeat_printed.out, repeat_printed.err) == ("the run was already recorded\n", "")
    assert connections == [(BASE, KEY), (BASE, KEY)]
    job_id = next(step.detail["job_id"] for step in result.steps if step.name == "job_created")
    stored = dependencies._scenario_run_repository.get_for_job(
        JobId(value=UUID(str(job_id))), caller.tenant_id
    )
    assert stored is not None
