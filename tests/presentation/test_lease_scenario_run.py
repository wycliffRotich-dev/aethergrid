from __future__ import annotations

import fnmatch
from collections.abc import Mapping

import pytest
from fastapi.testclient import TestClient

from scripts.lease_scenario import Cluster, Post, RunResult, run_scenario
from tests.support.lease_scenario import (
    World,
    age,
    build_cluster,
    get_of,
    make_client,
    post_of,
    silence_node_b,
)

# ADR 0113: a run through the API only. The World ages the stored times, so a
# run of about a minute takes a few seconds here.

STEP_NAMES = [
    "start_check",
    "heartbeat_a",
    "job_created",
    "worker_a_takes_job",
    "job_started_on_a",
    "lease_renewed_on_a",
    "lease_renewed_on_a",
    "worker_a_silent",
    "worker_b_takes_job",
    "job_started_on_b",
    "lease_renewed_on_b",
    "job_completed_on_b",
    "stale_renew_refused",
]

HISTORY = [
    "JobCreated",
    "JobScheduled",
    "LeaseAcquired",
    "WorkerAssigned",
    "JobReclaimed",
    "JobScheduled",
    "LeaseAcquired",
    "WorkerAssigned",
    "LeaseReleased",
    "JobCompleted",
]


def _set_up() -> tuple[TestClient, Cluster, World]:
    test_client = make_client()
    cluster = build_cluster(test_client)
    silence_node_b(cluster)
    return test_client, cluster, World()


def _run(
    test_client: TestClient,
    cluster: Cluster,
    world: World,
    post: Post | None = None,
) -> RunResult:
    return run_scenario(
        post or post_of(test_client),
        get_of(test_client),
        cluster,
        sleep=world.sleep,
        now=world.now,
    )


def _step(result: RunResult, name: str) -> Mapping[str, object]:
    return next(step.detail for step in result.steps if step.name == name)


def test_a_run_ends_ok_with_the_steps_in_order() -> None:
    test_client, cluster, world = _set_up()

    result = _run(test_client, cluster, world)

    assert result.ok is True
    assert result.failed_step is None
    assert [step.name for step in result.steps] == STEP_NAMES


def test_the_second_lease_is_held_by_worker_b_and_differs_from_the_first() -> None:
    test_client, cluster, world = _set_up()

    result = _run(test_client, cluster, world)

    first = _step(result, "worker_a_takes_job")
    second = _step(result, "worker_b_takes_job")
    assert first["worker_id"] == cluster.worker_a
    assert second["worker_id"] == cluster.worker_b
    assert first["job_id"] == second["job_id"]
    assert first["lease_id"] != second["lease_id"]


def test_the_stale_renew_is_refused_with_the_body_the_api_returned() -> None:
    test_client, cluster, world = _set_up()

    result = _run(test_client, cluster, world)

    refused = result.steps[-1]
    assert refused.name == "stale_renew_refused"
    assert refused.detail["status"] == 409
    direct = test_client.post(
        f"/workers/{cluster.worker_a}/lease/renew",
        json={"lease_id": _step(result, "worker_a_takes_job")["lease_id"]},
    )
    assert direct.status_code == 409
    assert refused.detail["body"] == direct.text


def test_the_job_history_of_a_run() -> None:
    test_client, cluster, world = _set_up()

    result = _run(test_client, cluster, world)

    job_id = _step(result, "job_created")["job_id"]
    events = test_client.get(f"/jobs/{job_id}/history").json()["events"]
    assert [event["event_type"] for event in events] == HISTORY


def test_the_job_is_completed_when_the_run_ends() -> None:
    test_client, cluster, world = _set_up()

    result = _run(test_client, cluster, world)

    job_id = _step(result, "job_created")["job_id"]
    assert test_client.get(f"/jobs/{job_id}").json()["status"] == "COMPLETED"


def test_step_times_are_in_utc_and_never_go_backwards() -> None:
    test_client, cluster, world = _set_up()

    result = _run(test_client, cluster, world)

    times = [step.at for step in result.steps]
    assert all(moment.tzinfo is not None for moment in times)
    assert times == sorted(times)


def test_a_run_fails_at_the_start_check_when_node_b_is_alive() -> None:
    test_client, cluster, world = _set_up()
    assert test_client.post(f"/nodes/{cluster.node_b}/heartbeat").status_code == 200

    result = _run(test_client, cluster, world)

    assert result.ok is False
    assert result.failed_step == "start_check"
    assert [step.name for step in result.steps] == ["start_check"]
    assert result.steps[0].detail == {"node_a_alive": True, "node_b_alive": True}
    assert test_client.get("/jobs").json()["jobs"] == []


def test_a_run_fails_when_the_stale_renew_is_accepted() -> None:
    test_client, cluster, world = _set_up()
    real = post_of(test_client)
    calls = 0

    def post(path: str, payload: Mapping[str, object]) -> tuple[int, str]:
        nonlocal calls
        if path == f"/workers/{cluster.worker_a}/lease/renew":
            calls += 1
            if calls == 3:
                return 200, "{}"
        return real(path, payload)

    result = _run(test_client, cluster, world, post)

    assert result.ok is False
    assert result.failed_step == "stale_renew_refused"
    assert result.steps[-2].name == "job_completed_on_b"
    assert result.steps[-1].detail["status"] == 200


def test_a_run_fails_when_worker_b_never_takes_the_job() -> None:
    test_client, cluster, world = _set_up()
    real = post_of(test_client)
    dropped = {
        f"/workers/{cluster.worker_b}/heartbeat",
        f"/nodes/{cluster.node_b}/heartbeat",
    }

    def post(path: str, payload: Mapping[str, object]) -> tuple[int, str]:
        if path in dropped:
            return 200, "{}"
        return real(path, payload)

    result = _run(test_client, cluster, world, post)

    assert result.ok is False
    assert result.failed_step == "worker_b_takes_job"
    assert result.steps[-1].name == "worker_b_takes_job"


def test_a_run_fails_at_the_start_check_when_node_a_is_not_alive() -> None:
    test_client, cluster, world = _set_up()
    age(120)

    result = _run(test_client, cluster, world)

    assert result.ok is False
    assert result.failed_step == "start_check"
    assert result.steps[0].detail == {"node_a_alive": False, "node_b_alive": False}
    assert test_client.get("/jobs").json()["jobs"] == []


# One call of a run is answered badly. The run must end as failed and name the
# step that made the call (ADR 0113, decision 6). A case fails the call it names
# and every later call to the same path.
OK_EMPTY = (200, "{}")
BAD = (500, "{}")
BAD_WITH_ID = (500, '{"id": "00000000-0000-4000-8000-000000000009"}')
BAD_RUNNING = (500, '{"running_job": {"status": "RUNNING"}}')
CREATED_WITHOUT_ID = (201, "{}")

REFUSED_CALLS = [
    ("heartbeat_a_worker", "POST", "/workers/{a}/heartbeat", 1, BAD, "heartbeat_a"),
    ("heartbeat_a_node", "POST", "/nodes/{na}/heartbeat", 1, BAD, "heartbeat_a"),
    ("job_create_error", "POST", "/jobs", 1, BAD_WITH_ID, "job_created"),
    ("job_create_without_id", "POST", "/jobs", 1, CREATED_WITHOUT_ID, "job_created"),
    ("worker_a_unreadable", "GET", "/workers/{a}", 1, BAD, "worker_a_takes_job"),
    (
        "start_on_a_error",
        "POST",
        "/workers/{a}/jobs/*/start",
        1,
        BAD_RUNNING,
        "job_started_on_a",
    ),
    (
        "start_on_a_not_running",
        "POST",
        "/workers/{a}/jobs/*/start",
        1,
        OK_EMPTY,
        "job_started_on_a",
    ),
    ("first_renew_on_a", "POST", "/workers/{a}/lease/renew", 1, BAD, "lease_renewed_on_a"),
    ("second_renew_on_a", "POST", "/workers/{a}/lease/renew", 2, BAD, "lease_renewed_on_a"),
    (
        "start_on_b_error",
        "POST",
        "/workers/{b}/jobs/*/start",
        1,
        BAD_RUNNING,
        "job_started_on_b",
    ),
    (
        "start_on_b_not_running",
        "POST",
        "/workers/{b}/jobs/*/start",
        1,
        OK_EMPTY,
        "job_started_on_b",
    ),
    ("renew_on_b", "POST", "/workers/{b}/lease/renew", 1, BAD, "lease_renewed_on_b"),
    ("complete_on_b", "POST", "/workers/{b}/jobs/*/complete", 1, BAD, "job_completed_on_b"),
]


@pytest.mark.parametrize(
    ("method", "pattern", "nth", "answer", "step"),
    [case[1:] for case in REFUSED_CALLS],
    ids=[case[0] for case in REFUSED_CALLS],
)
def test_a_bad_answer_ends_the_run_at_the_step_that_made_the_call(
    method: str,
    pattern: str,
    nth: int,
    answer: tuple[int, str],
    step: str,
) -> None:
    test_client, cluster, world = _set_up()
    target = pattern.format(a=cluster.worker_a, b=cluster.worker_b, na=cluster.node_a)
    seen = 0

    def matches(path: str) -> bool:
        nonlocal seen
        if not fnmatch.fnmatchcase(path, target):
            return False
        seen += 1
        return seen >= nth

    real_post = post_of(test_client)
    real_get = get_of(test_client)

    def post(path: str, payload: Mapping[str, object]) -> tuple[int, str]:
        if method == "POST" and matches(path):
            return answer
        return real_post(path, payload)

    def get(path: str) -> tuple[int, str]:
        if method == "GET" and matches(path):
            return answer
        return real_get(path)

    result = run_scenario(post, get, cluster, sleep=world.sleep, now=world.now)

    assert result.ok is False
    assert result.failed_step == step
    assert result.steps[-1].name == step
