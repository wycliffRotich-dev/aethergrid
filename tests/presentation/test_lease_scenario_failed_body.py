"""ADR 0114, slice 5, rule 4: a failed run always reaches the failed-run exit.

A failed step keeps the answer of the API that made it fail, cut to a fixed
number of characters. Without the cut a failed result could pass the cap of
the result file and be refused as too large, which is a usage error and not
a failed run. The answer used here is the worst case for size: a character
that a JSON writer may spell with twelve bytes.
"""

from __future__ import annotations

import fnmatch
import os
from collections.abc import Mapping
from pathlib import Path

import pytest

from scripts.lease_scenario import MAX_FAILED_BODY_CHARS, RunResult, run_scenario
from scripts.lease_scenario_cli import EXIT_FAILED_RUN, main
from scripts.lease_scenario_io import result_to_json
from scripts.lease_scenario_record_io import MAX_RESULT_BYTES
from tests.support.lease_scenario import (
    World,
    build_cluster,
    get_of,
    make_client,
    post_of,
    silence_node_b,
)

BASE = "http://127.0.0.1:8000"
KEY = "failed-body-test-key"
LONG_ANSWER = "\U0001f600" * 100_000

# (id, path pattern, the call to answer badly, status of the answer, failed step).
# A case answers the call it names and every later call to the same path.
FAILING_CALLS = [
    ("job_created", "/jobs", 1, 500, "job_created"),
    ("start_on_a", "/workers/{a}/jobs/*/start", 1, 500, "job_started_on_a"),
    ("first_renew_on_a", "/workers/{a}/lease/renew", 1, 500, "lease_renewed_on_a"),
    ("second_renew_on_a", "/workers/{a}/lease/renew", 2, 500, "lease_renewed_on_a"),
    ("start_on_b", "/workers/{b}/jobs/*/start", 1, 500, "job_started_on_b"),
    ("renew_on_b", "/workers/{b}/lease/renew", 1, 500, "lease_renewed_on_b"),
    ("complete_on_b", "/workers/{b}/jobs/*/complete", 1, 500, "job_completed_on_b"),
    ("stale_renew_accepted", "/workers/{a}/lease/renew", 3, 200, "stale_renew_refused"),
]


def _failed_run(pattern: str, nth: int, answer: tuple[int, str]) -> RunResult:
    test_client = make_client()
    cluster = build_cluster(test_client)
    silence_node_b(cluster)
    world = World()
    target = pattern.format(a=cluster.worker_a, b=cluster.worker_b)
    seen = 0
    real_post = post_of(test_client)

    def post(path: str, payload: Mapping[str, object]) -> tuple[int, str]:
        nonlocal seen
        if fnmatch.fnmatchcase(path, target):
            seen += 1
            if seen >= nth:
                return answer
        return real_post(path, payload)

    return run_scenario(post, get_of(test_client), cluster, sleep=world.sleep, now=world.now)


@pytest.mark.parametrize(
    ("pattern", "nth", "status", "step"),
    [case[1:] for case in FAILING_CALLS],
    ids=[case[0] for case in FAILING_CALLS],
)
def test_a_failed_run_with_a_long_answer_is_cut_and_reaches_the_failed_run_exit(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    pattern: str,
    nth: int,
    status: int,
    step: str,
) -> None:
    result = _failed_run(pattern, nth, (status, LONG_ANSWER))

    assert result.ok is False
    assert result.failed_step == step
    assert result.steps[-1].detail["body"] == LONG_ANSWER[:MAX_FAILED_BODY_CHARS]
    text = result_to_json(result)
    assert len(text.encode("utf-8")) <= MAX_RESULT_BYTES

    saved = tmp_path / "result.json"
    saved.write_text(text + "\n")
    key_file = tmp_path / "key"
    key_file.write_text(KEY + "\n")
    os.chmod(key_file, 0o600)

    def transport(base_url: str, key: str) -> object:
        raise AssertionError("a failed run must not connect")

    code = main(
        [
            "record",
            "--base-url", BASE,
            "--key-file", str(key_file),
            "--result-file", str(saved),
        ],
        transport=transport,  # type: ignore[arg-type]
    )

    out, err = capsys.readouterr()
    assert code == EXIT_FAILED_RUN
    assert (out, err) == ("", "the run failed, so nothing is recorded\n")


def test_a_body_of_exactly_the_limit_is_kept_whole() -> None:
    body = "x" * MAX_FAILED_BODY_CHARS

    result = _failed_run("/jobs", 1, (500, body))

    assert result.steps[-1].detail["body"] == body


def test_a_body_one_character_over_the_limit_is_cut_to_the_limit() -> None:
    body = "x" * (MAX_FAILED_BODY_CHARS + 1)

    result = _failed_run("/jobs", 1, (500, body))

    assert result.steps[-1].detail["body"] == "x" * MAX_FAILED_BODY_CHARS
