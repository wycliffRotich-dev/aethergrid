"""ADR 0114, slice 5: no answer of the API can crash the driver or swell a result.

A value that the driver keeps from an answer is checked where it is read. A wrong
value fails the step that read it, so the result stays under the cap of the
result file and the record command can tell a failed run from a damaged one.
"""

from __future__ import annotations

import fnmatch
import json
from collections.abc import Callable, Mapping
from uuid import uuid4

import pytest

from scripts.lease_scenario import RunResult, run_scenario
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

Answer = tuple[int, str]
Change = Callable[[Answer], Answer]

LONG = "x" * 100_000
LONG_TIME = "2026-12-08T09:00:00." + "1" * 100_000 + "+00:00"
NESTED = "[" * 100_000 + "]" * 100_000


def _replaced(status: int, body: str) -> Change:
    return lambda answer: (status, body)


def _same_status(body: str) -> Change:
    return lambda answer: (answer[0], body)


def _running(field: str, value: object) -> Change:
    def change(answer: Answer) -> Answer:
        parsed = json.loads(answer[1])
        if not isinstance(parsed.get("running_job"), dict):
            return answer
        parsed["running_job"][field] = value
        return answer[0], json.dumps(parsed)

    return change


# (id, method, path pattern, first call to change, change, step that must fail)
CASES = [
    ("node answer nested", "get", "/nodes/*", 1, _replaced(200, NESTED), "start_check"),
    ("job answer nested", "post", "/jobs", 1, _replaced(201, NESTED), "job_created"),
    ("job id long", "post", "/jobs", 1,
     _replaced(201, json.dumps({"id": LONG})), "job_created"),
    ("job id not canonical", "post", "/jobs", 1,
     _replaced(201, json.dumps({"id": "{" + str(uuid4()) + "}"})), "job_created"),
    ("lease id of a long", "get", "/workers/{a}", 1,
     _running("lease_id", LONG), "worker_a_takes_job"),
    ("expiry of a long", "get", "/workers/{a}", 1,
     _running("lease_expires_at", LONG_TIME), "worker_a_takes_job"),
    ("expiry of a an object", "get", "/workers/{a}", 1,
     _running("lease_expires_at", {"x": LONG}), "worker_a_takes_job"),
    ("renewed expiry of a long", "post", "/workers/{a}/lease/renew", 1,
     _running("lease_expires_at", LONG_TIME), "lease_renewed_on_a"),
    ("lease id of b long", "get", "/workers/{b}", 1,
     _running("lease_id", LONG), "worker_b_takes_job"),
    ("expiry of b long", "get", "/workers/{b}", 1,
     _running("lease_expires_at", LONG_TIME), "worker_b_takes_job"),
    ("renewed expiry of b long", "post", "/workers/{b}/lease/renew", 1,
     _running("lease_expires_at", LONG_TIME), "lease_renewed_on_b"),
    ("stale refusal body long", "post", "/workers/{a}/lease/renew", 3,
     _same_status(LONG), "stale_renew_refused"),
]


def _run(method: str, pattern: str, nth: int, change: Change) -> RunResult:
    test_client = make_client()
    cluster = build_cluster(test_client)
    silence_node_b(cluster)
    world = World()
    target = pattern.format(a=cluster.worker_a, b=cluster.worker_b)
    seen = 0

    def changed(called: str, path: str, answer: Answer) -> Answer:
        nonlocal seen
        if called == method and fnmatch.fnmatchcase(path, target):
            seen += 1
            if seen >= nth:
                return change(answer)
        return answer

    real_post = post_of(test_client)
    real_get = get_of(test_client)

    def post(path: str, payload: Mapping[str, object]) -> Answer:
        return changed("post", path, real_post(path, payload))

    def get(path: str) -> Answer:
        return changed("get", path, real_get(path))

    return run_scenario(post, get, cluster, sleep=world.sleep, now=world.now)


@pytest.mark.parametrize(
    ("method", "pattern", "nth", "change", "step"),
    [case[1:] for case in CASES],
    ids=[case[0] for case in CASES],
)
def test_a_wrong_answer_fails_its_step_and_the_result_stays_small(
    method: str, pattern: str, nth: int, change: Change, step: str
) -> None:
    result = _run(method, pattern, nth, change)

    assert result.ok is False
    assert result.failed_step == step
    assert len(result_to_json(result).encode("utf-8")) <= MAX_RESULT_BYTES


def test_limit_a_refusal_body_of_512_characters_passes() -> None:
    result = _run("post", "/workers/{a}/lease/renew", 3, _same_status("x" * 512))

    assert result.ok is True
    assert result.steps[-1].detail["body"] == "x" * 512


def test_limit_a_refusal_body_of_513_characters_fails() -> None:
    result = _run("post", "/workers/{a}/lease/renew", 3, _same_status("x" * 513))

    assert result.failed_step == "stale_renew_refused"


def test_limit_a_time_of_32_characters_is_kept() -> None:
    time = "2026-12-08T09:00:00.123456+00:00"

    result = _run("get", "/workers/{a}", 1, _running("lease_expires_at", time))

    assert len(time) == 32
    assert result.ok is True


@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("lease_expires_at", "2026-12-08T09:00:00.1234567+00:00", id="33 long"),
        pytest.param("lease_expires_at", "2026-12-08T09:00:00", id="no time zone"),
        pytest.param("lease_expires_at", "soon", id="not a time"),
        pytest.param("lease_id", "lease-1", id="not a uuid"),
    ],
)
def test_short_wrong_values_are_refused(field: str, value: str) -> None:
    result = _run("get", "/workers/{a}", 1, _running(field, value))

    assert result.failed_step == "worker_a_takes_job"


def test_the_same_lease_given_to_b_fails_the_take_by_b() -> None:
    seen: list[str] = []

    def repeat_the_first_lease(answer: Answer) -> Answer:
        parsed = json.loads(answer[1])
        running = parsed.get("running_job")
        if not isinstance(running, dict):
            return answer
        seen.append(running["lease_id"])
        running["lease_id"] = seen[0]
        return answer[0], json.dumps(parsed)

    result = _run("get", "/workers/*", 1, repeat_the_first_lease)

    assert result.failed_step == "worker_b_takes_job"
    assert len(set(seen)) == 2
