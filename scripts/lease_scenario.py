"""
The lease scenario driver (ADR 0113).

It plays the two workers of the scenario through the routes of the API and
nothing else. It takes the calls it makes, the sleep and the clock as
arguments, so a test can run a whole minute in seconds.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

Post = Callable[[str, Mapping[str, object]], tuple[int, str]]
Get = Callable[[str], tuple[int, str]]
Sleep = Callable[[float], None]
Now = Callable[[], datetime]


@dataclass(frozen=True)
class Cluster:
    """The two standing nodes and the worker on each (ADR 0113, decision 2)."""

    node_a: str
    node_b: str
    worker_a: str
    worker_b: str


@dataclass(frozen=True)
class Step:
    """One step of a run: its name, its UTC time and what the driver saw."""

    name: str
    at: datetime
    detail: Mapping[str, object]


@dataclass(frozen=True)
class RunResult:
    """The result of a run (ADR 0113, decision 7)."""

    ok: bool
    failed_step: str | None
    steps: tuple[Step, ...]


JOB_PAYLOAD: Mapping[str, object] = {
    "cpu_cores": 1,
    "memory_mib": 512,
    "vram_mib": 0,
    "max_retries": 1,
}

# Seconds. A lease lasts 30 and a worker renews it every 10 (ADR 0113).
POLL_SECONDS = 1.0
RENEW_SECONDS = 10.0
HEARTBEAT_SECONDS = 5.0
TAKE_LIMIT_SECONDS = 10.0
SILENCE_LIMIT_SECONDS = 60.0

# A failed step keeps the answer that made it fail, cut to this many characters,
# so that a failed result stays inside the cap of the result file and the
# record command reaches its failed-run exit.
MAX_FAILED_BODY_CHARS = 512
MAX_REFUSAL_BODY_CHARS = 512
# A time with microseconds and an offset, the longest the API writes.
MAX_TIME_CHARS = 32


class _Recorder:
    def __init__(self, now: Now) -> None:
        self._now = now
        self.steps: list[Step] = []

    def add(self, name: str, **detail: object) -> None:
        self.steps.append(Step(name=name, at=self._now(), detail=dict(detail)))

    def done(self) -> RunResult:
        return RunResult(ok=True, failed_step=None, steps=tuple(self.steps))

    def fail(self, name: str, **detail: object) -> RunResult:
        body = detail.get("body")
        if isinstance(body, str):
            detail["body"] = body[:MAX_FAILED_BODY_CHARS]
        self.add(name, **detail)
        return RunResult(ok=False, failed_step=name, steps=tuple(self.steps))


def canonical_id(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = UUID(value)
    except ValueError:
        return None
    return value if str(parsed) == value else None


def _time_text(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > MAX_TIME_CHARS:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return value if parsed.tzinfo is not None else None


def _as_dict(body: str) -> dict[str, Any] | None:
    try:
        value = json.loads(body)
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


def _node_alive(get: Get, node_id: str) -> bool | None:
    status, body = get(f"/nodes/{node_id}")
    parsed = _as_dict(body)
    if status != 200 or parsed is None:
        return None
    alive = parsed.get("is_alive")
    return alive if isinstance(alive, bool) else None


def _heartbeat(post: Post, worker_id: str, node_id: str) -> tuple[int, int]:
    worker_status, _ = post(f"/workers/{worker_id}/heartbeat", {})
    node_status, _ = post(f"/nodes/{node_id}/heartbeat", {})
    return worker_status, node_status


def _running_job(body: str) -> dict[str, Any] | None:
    parsed = _as_dict(body)
    if parsed is None:
        return None
    running = parsed.get("running_job")
    return running if isinstance(running, dict) else None


def _held(get: Get, worker_id: str) -> dict[str, Any] | None:
    status, body = get(f"/workers/{worker_id}")
    if status != 200:
        return None
    return _running_job(body)


def _wait_for_hold(
    get: Get,
    sleep: Sleep,
    worker_id: str,
    job_id: str,
    *,
    interval: float,
    limit: float,
    each: Callable[[], object] | None = None,
) -> dict[str, Any] | None:
    waited = 0.0
    while waited < limit:
        if each is not None:
            each()
        sleep(interval)
        waited += interval
        held = _held(get, worker_id)
        if held is not None and held.get("id") == job_id:
            return held
    return None


def _job_status(body: str) -> object:
    running = _running_job(body)
    return running.get("status") if running is not None else None


def _lease_expiry(body: str) -> object:
    running = _running_job(body)
    return running.get("lease_expires_at") if running is not None else None


def run_scenario(
    post: Post,
    get: Get,
    cluster: Cluster,
    *,
    sleep: Sleep,
    now: Now,
) -> RunResult:
    run = _Recorder(now)

    a_alive = _node_alive(get, cluster.node_a)
    b_alive = _node_alive(get, cluster.node_b)
    if a_alive is not True or b_alive is not False:
        return run.fail("start_check", node_a_alive=a_alive, node_b_alive=b_alive)
    run.add("start_check", node_a_alive=a_alive, node_b_alive=b_alive)

    worker_status, node_status = _heartbeat(post, cluster.worker_a, cluster.node_a)
    if worker_status != 200 or node_status != 200:
        return run.fail(
            "heartbeat_a", worker_status=worker_status, node_status=node_status
        )
    run.add(
        "heartbeat_a",
        worker_id=cluster.worker_a,
        node_id=cluster.node_a,
        worker_status=worker_status,
        node_status=node_status,
    )

    status, body = post("/jobs", JOB_PAYLOAD)
    created = _as_dict(body)
    job_id = canonical_id(created.get("id")) if created is not None else None
    if status != 201 or job_id is None:
        return run.fail("job_created", status=status, body=body)
    run.add("job_created", job_id=job_id, max_retries=JOB_PAYLOAD["max_retries"])

    held = _wait_for_hold(
        get,
        sleep,
        cluster.worker_a,
        job_id,
        interval=POLL_SECONDS,
        limit=TAKE_LIMIT_SECONDS,
    )
    first_lease = canonical_id(held.get("lease_id")) if held is not None else None
    first_expiry = _time_text(held.get("lease_expires_at")) if held is not None else None
    if first_lease is None or first_expiry is None:
        return run.fail("worker_a_takes_job", worker_id=cluster.worker_a, job_id=job_id)
    run.add(
        "worker_a_takes_job",
        worker_id=cluster.worker_a,
        job_id=job_id,
        lease_id=first_lease,
        lease_expires_at=first_expiry,
    )

    status, body = post(f"/workers/{cluster.worker_a}/jobs/{job_id}/start", {})
    if status != 200 or _job_status(body) != "RUNNING":
        return run.fail("job_started_on_a", status=status, body=body)
    run.add("job_started_on_a", status=status, job_status="RUNNING")

    for _ in range(2):
        sleep(RENEW_SECONDS)
        status, body = post(
            f"/workers/{cluster.worker_a}/lease/renew", {"lease_id": first_lease}
        )
        expiry = _time_text(_lease_expiry(body))
        if status != 200 or expiry is None:
            return run.fail("lease_renewed_on_a", status=status, body=body)
        run.add("lease_renewed_on_a", status=status, lease_expires_at=expiry)

    run.add("worker_a_silent", worker_id=cluster.worker_a)

    held = _wait_for_hold(
        get,
        sleep,
        cluster.worker_b,
        job_id,
        interval=HEARTBEAT_SECONDS,
        limit=SILENCE_LIMIT_SECONDS,
        each=lambda: _heartbeat(post, cluster.worker_b, cluster.node_b),
    )
    second_lease = canonical_id(held.get("lease_id")) if held is not None else None
    second_expiry = _time_text(held.get("lease_expires_at")) if held is not None else None
    if second_lease is None or second_expiry is None or second_lease == first_lease:
        return run.fail("worker_b_takes_job", worker_id=cluster.worker_b, job_id=job_id)
    run.add(
        "worker_b_takes_job",
        worker_id=cluster.worker_b,
        job_id=job_id,
        lease_id=second_lease,
        lease_expires_at=second_expiry,
    )

    status, body = post(f"/workers/{cluster.worker_b}/jobs/{job_id}/start", {})
    if status != 200 or _job_status(body) != "RUNNING":
        return run.fail("job_started_on_b", status=status, body=body)
    run.add("job_started_on_b", status=status, job_status="RUNNING")

    sleep(RENEW_SECONDS)
    status, body = post(
        f"/workers/{cluster.worker_b}/lease/renew", {"lease_id": second_lease}
    )
    expiry = _time_text(_lease_expiry(body))
    if status != 200 or expiry is None:
        return run.fail("lease_renewed_on_b", status=status, body=body)
    run.add("lease_renewed_on_b", status=status, lease_expires_at=expiry)

    status, body = post(
        f"/workers/{cluster.worker_b}/jobs/{job_id}/complete",
        {"exit_code": 0, "lease_id": second_lease},
    )
    if status != 200:
        return run.fail("job_completed_on_b", status=status, body=body)
    run.add("job_completed_on_b", status=status)

    status, body = post(
        f"/workers/{cluster.worker_a}/lease/renew", {"lease_id": first_lease}
    )
    if status != 409 or len(body) > MAX_REFUSAL_BODY_CHARS:
        return run.fail("stale_renew_refused", status=status, body=body)
    run.add("stale_renew_refused", status=status, body=body, lease_id=first_lease)

    return run.done()
