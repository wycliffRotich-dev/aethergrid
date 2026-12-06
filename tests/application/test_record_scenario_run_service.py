"""
ADR 0114, decisions 5 and 6, and the rules of the slice 3 entries under
Progress. Each rejection case breaks exactly one rule of a consistent run
and expects one reason code and no record.
"""

from __future__ import annotations

import inspect
import threading
from collections.abc import Callable
from dataclasses import (
    FrozenInstanceError,
    dataclass,
    field,
    fields,
    is_dataclass,
    replace,
)
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.application.services.record_scenario_run_service import (
    RecordScenarioRunService,
    ScenarioRunRecording,
)
from app.domain.entities.event import Event
from app.domain.entities.job import Job
from app.domain.entities.lease import DEFAULT_LEASE_DURATION
from app.domain.entities.lease_reclaim import LeaseReclaim
from app.domain.entities.lease_refusal import LeaseRefusal
from app.domain.entities.scenario_run import ScenarioRun
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.enums.job_status import JobStatus
from app.domain.enums.lease_recovery_path import LeaseRecoveryPath
from app.domain.enums.lease_refusal_operation import LeaseRefusalOperation
from app.domain.enums.lease_refusal_reason import LeaseRefusalReason
from app.domain.enums.scenario_run_rejection_reason import (
    ScenarioRunRejectionReason,
)
from app.domain.exceptions.lease_not_found_error import LeaseNotFoundError
from app.domain.exceptions.no_active_lease_error import NoActiveLeaseError
from app.domain.exceptions.scenario_run_rejected import ScenarioRunRejected
from app.domain.value_objects.event_id import EventId
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.tenant_id import TenantId
from app.domain.value_objects.worker_id import WorkerId
from app.infrastructure.repositories.in_memory_event_repository import (
    InMemoryEventRepository,
)
from app.infrastructure.repositories.in_memory_job_repository import (
    InMemoryJobRepository,
)
from app.infrastructure.repositories.in_memory_lease_reclaim_repository import (
    InMemoryLeaseReclaimRepository,
)
from app.infrastructure.repositories.in_memory_lease_refusal_repository import (
    InMemoryLeaseRefusalRepository,
)
from app.infrastructure.repositories.in_memory_scenario_run_repository import (
    InMemoryScenarioRunRepository,
)
from tests.support.jobs import make_job

R = ScenarioRunRejectionReason

CREATED = "JobCreated"
ACQUIRED = "LeaseAcquired"
RECLAIMED = "JobReclaimed"
COMPLETED = "JobCompleted"

# The positions of the five named events in a consistent world.
FIRST_ACQUIRED = 1
RECLAIMED_AT = 2
SECOND_ACQUIRED = 3
COMPLETED_AT = 4


@dataclass
class _World:
    base: datetime
    tenant_id: TenantId
    job_id: JobId
    lease_id: UUID
    worker_id: WorkerId
    jobs: list[Job]
    reclaims: list[LeaseReclaim]
    refusals: list[LeaseRefusal]
    events: list[Event]
    status: int
    body: str
    scenario_runs: InMemoryScenarioRunRepository = field(
        default_factory=InMemoryScenarioRunRepository
    )


Change = Callable[[_World], None]


def _expected_body(worker_id: WorkerId) -> str:
    # Written out by hand on purpose: the service builds its text from the
    # exception class, and this must not share a mistake with that code.
    return '{"detail":"' + str(NoActiveLeaseError(worker_id)) + '"}'


def _event(
    job_id: JobId,
    tenant_id: TenantId,
    event_type: str,
    at: datetime,
    aggregate_type: str = "Job",
) -> Event:
    return Event(
        id=EventId.new(),
        aggregate_id=str(job_id),
        aggregate_type=aggregate_type,
        event_type=event_type,
        tenant_id=tenant_id,
        occurred_at=at,
    )


def _world(offset: timedelta = timedelta(hours=-1)) -> _World:
    """
    A consistent run: a lease of 30 seconds renewed once, reclaimed by the
    expired lease path, a second lease, completion, and then the refused
    renew of the worker that held the first lease.
    """
    base = datetime.now(UTC) + offset
    tenant_id = DEFAULT_TENANT_ID
    job = make_job(status=JobStatus.COMPLETED, tenant_id=tenant_id)
    worker_id = WorkerId.new()

    lease_acquired_at = base + timedelta(milliseconds=300)
    lease_expires_at = lease_acquired_at + timedelta(seconds=50)
    reclaimed_at = lease_expires_at + timedelta(milliseconds=200)
    second_acquired_at = reclaimed_at + timedelta(milliseconds=1200)
    completed_at = second_acquired_at + timedelta(seconds=15)

    reclaim = LeaseReclaim(
        id=uuid4(),
        tenant_id=tenant_id,
        lease_id=uuid4(),
        worker_id=worker_id,
        job_id=job.id,
        lease_acquired_at=lease_acquired_at,
        lease_expires_at=lease_expires_at,
        reclaimed_at=reclaimed_at,
        recovered_by=LeaseRecoveryPath.EXPIRED_LEASE,
    )
    refusal = LeaseRefusal(
        id=uuid4(),
        tenant_id=tenant_id,
        lease_id=reclaim.lease_id,
        worker_id=worker_id,
        job_id=job.id,
        operation=LeaseRefusalOperation.RENEW,
        reason=LeaseRefusalReason.NO_ACTIVE_LEASE,
        refused_at=completed_at + timedelta(milliseconds=100),
    )
    events = [
        _event(job.id, tenant_id, CREATED, base),
        _event(
            job.id, tenant_id, ACQUIRED,
            lease_acquired_at + timedelta(milliseconds=5),
        ),
        _event(
            job.id, tenant_id, RECLAIMED,
            reclaimed_at + timedelta(milliseconds=5),
        ),
        _event(job.id, tenant_id, ACQUIRED, second_acquired_at),
        _event(job.id, tenant_id, COMPLETED, completed_at),
    ]

    return _World(
        base=base,
        tenant_id=tenant_id,
        job_id=job.id,
        lease_id=reclaim.lease_id,
        worker_id=worker_id,
        jobs=[job],
        reclaims=[reclaim],
        refusals=[refusal],
        events=events,
        status=409,
        body=_expected_body(worker_id),
    )


def _service(
    world: _World,
    job_repository: InMemoryJobRepository | None = None,
    event_repository: InMemoryEventRepository | None = None,
) -> RecordScenarioRunService:
    jobs = job_repository if job_repository is not None else InMemoryJobRepository()
    events = (
        event_repository
        if event_repository is not None
        else InMemoryEventRepository()
    )
    reclaims = InMemoryLeaseReclaimRepository()
    refusals = InMemoryLeaseRefusalRepository()

    for job in world.jobs:
        jobs.save(job)
    for event in world.events:
        events.save(event)
    for reclaim in world.reclaims:
        reclaims.save(reclaim)
    for refusal in world.refusals:
        refusals.save(refusal)

    return RecordScenarioRunService(
        job_repository=jobs,
        event_repository=events,
        lease_reclaim_repository=reclaims,
        lease_refusal_repository=refusals,
        scenario_run_repository=world.scenario_runs,
    )


def _call(
    service: RecordScenarioRunService,
    world: _World,
    **overrides: Any,
) -> ScenarioRun:
    recording: ScenarioRunRecording = _call_result(service, world, **overrides)
    return recording.run


def _nothing_recorded(world: _World) -> bool:
    return world.scenario_runs.list_recent(world.tenant_id, 10) == []


def _set(world: _World, **changes: Any) -> None:
    for name, value in changes.items():
        setattr(world, name, value)


def _retime(world: _World, index: int, at: datetime) -> None:
    world.events[index] = replace(world.events[index], occurred_at=at)


def _swap(world: _World, first: int, second: int) -> None:
    a = world.events[first].occurred_at
    b = world.events[second].occurred_at
    _retime(world, first, b)
    _retime(world, second, a)


def _drop(world: _World, index: int) -> None:
    del world.events[index]


def _extra(
    world: _World,
    event_type: str,
    aggregate_type: str = "Job",
    seconds: int = 7,
) -> None:
    world.events.append(
        _event(
            world.job_id,
            world.tenant_id,
            event_type,
            world.base + timedelta(seconds=seconds),
            aggregate_type,
        )
    )


def _set_reclaim(world: _World, **changes: Any) -> None:
    world.reclaims[0] = replace(world.reclaims[0], **changes)


def _set_refusal(world: _World, **changes: Any) -> None:
    world.refusals[0] = replace(world.refusals[0], **changes)


def _set_job(world: _World, status: JobStatus, tenant_id: TenantId) -> None:
    world.jobs[:] = [make_job(id=world.job_id, status=status, tenant_id=tenant_id)]


def _all_events_of_another_tenant(world: _World) -> None:
    other = TenantId.new()
    world.events[:] = [replace(event, tenant_id=other) for event in world.events]


def _all_events_of_another_job(world: _World) -> None:
    other = str(JobId.new())
    world.events[:] = [replace(event, aggregate_id=other) for event in world.events]


def _case(case_id: str, reason: ScenarioRunRejectionReason, change: Change) -> Any:
    return pytest.param(change, reason, id=case_id)


NAMES = [
    "JobCreated",
    "first-LeaseAcquired",
    "JobReclaimed",
    "second-LeaseAcquired",
    "JobCompleted",
]

REJECTIONS = [
    # The job.
    _case("job-missing", R.NOT_FOUND, lambda w: w.jobs.clear()),
    _case(
        "job-of-another-tenant",
        R.NOT_FOUND,
        lambda w: _set_job(w, JobStatus.COMPLETED, TenantId.new()),
    ),
    *[
        _case(
            f"job-{status.value.lower()}",
            R.JOB_NOT_COMPLETED,
            lambda w, s=status: _set_job(w, s, w.tenant_id),
        )
        for status in JobStatus
        if status is not JobStatus.COMPLETED
    ],
    # The record of the reclaimed lease.
    _case("no-reclaim-record", R.NO_RECLAIM, lambda w: w.reclaims.clear()),
    _case(
        "reclaim-record-of-another-tenant",
        R.NO_RECLAIM,
        lambda w: _set_reclaim(w, tenant_id=TenantId.new()),
    ),
    _case(
        "reclaim-record-names-another-job",
        R.RECLAIM_WRONG_JOB,
        lambda w: _set_reclaim(w, job_id=JobId.new()),
    ),
    _case(
        "reclaimed-by-the-offline-node-path",
        R.RECLAIM_WRONG_PATH,
        lambda w: _set_reclaim(w, recovered_by=LeaseRecoveryPath.OFFLINE_NODE),
    ),
    _case(
        "reclaimed-by-the-worker-registered-path",
        R.RECLAIM_WRONG_PATH,
        lambda w: _set_reclaim(w, recovered_by=LeaseRecoveryPath.WORKER_REGISTERED),
    ),
    # The refusal of the stale renew.
    _case("no-refusal", R.NO_REFUSAL, lambda w: w.refusals.clear()),
    _case(
        "refusal-of-a-release",
        R.NO_REFUSAL,
        lambda w: _set_refusal(w, operation=LeaseRefusalOperation.RELEASE),
    ),
    _case(
        "refusal-with-reason-lease-not-current",
        R.NO_REFUSAL,
        lambda w: _set_refusal(w, reason=LeaseRefusalReason.LEASE_NOT_CURRENT),
    ),
    _case(
        "refusal-of-a-release-with-reason-lease-not-current",
        R.NO_REFUSAL,
        lambda w: _set_refusal(
            w,
            operation=LeaseRefusalOperation.RELEASE,
            reason=LeaseRefusalReason.LEASE_NOT_CURRENT,
        ),
    ),
    _case(
        "refusal-of-another-tenant",
        R.NO_REFUSAL,
        lambda w: _set_refusal(w, tenant_id=TenantId.new()),
    ),
    _case(
        "refusal-of-another-lease",
        R.NO_REFUSAL,
        lambda w: _set_refusal(w, lease_id=uuid4()),
    ),
    _case(
        "refusal-made-by-another-worker",
        R.REFUSAL_WRONG_WORKER,
        lambda w: _set_refusal(w, worker_id=WorkerId.new()),
    ),
    _case(
        "refusal-names-another-job",
        R.REFUSAL_WRONG_JOB,
        lambda w: _set_refusal(w, job_id=JobId.new()),
    ),
    # The events: the counts.
    *[
        _case(f"no-{name}", R.EVENTS_WRONG_COUNT, lambda w, i=index: _drop(w, i))
        for index, name in enumerate(NAMES)
    ],
    _case("second-JobCreated", R.EVENTS_WRONG_COUNT, lambda w: _extra(w, CREATED)),
    _case("third-LeaseAcquired", R.EVENTS_WRONG_COUNT, lambda w: _extra(w, ACQUIRED)),
    _case("second-JobReclaimed", R.EVENTS_WRONG_COUNT, lambda w: _extra(w, RECLAIMED)),
    _case("second-JobCompleted", R.EVENTS_WRONG_COUNT, lambda w: _extra(w, COMPLETED)),
    _case(
        "JobCancelled-in-place-of-JobReclaimed",
        R.EVENTS_WRONG_COUNT,
        lambda w: w.events.__setitem__(
            RECLAIMED_AT, replace(w.events[RECLAIMED_AT], event_type="JobCancelled")
        ),
    ),
    _case(
        "JobCompleted-of-another-aggregate-type-only",
        R.EVENTS_WRONG_COUNT,
        lambda w: (_drop(w, COMPLETED_AT), _extra(w, COMPLETED, "Worker"))[0],
    ),
    _case("events-of-another-tenant-only", R.EVENTS_WRONG_COUNT, _all_events_of_another_tenant),
    _case("events-of-another-job-only", R.EVENTS_WRONG_COUNT, _all_events_of_another_job),
    # The events: the order.
    *[
        _case(
            f"order-of-{NAMES[a]}-and-{NAMES[b]}-swapped",
            R.EVENTS_OUT_OF_ORDER,
            lambda w, a=a, b=b: _swap(w, a, b),
        )
        for a, b in [(0, 1), (1, 2), (2, 3), (3, 4), (0, 4), (0, 2)]
    ],
    # The events against the record of the reclaimed lease.
    _case(
        "JobReclaimed-before-the-reclaim-record",
        R.RECLAIMED_EVENT_TOO_EARLY,
        lambda w: _retime(
            w, RECLAIMED_AT,
            w.reclaims[0].reclaimed_at - timedelta(milliseconds=1),
        ),
    ),
    _case(
        "first-LeaseAcquired-before-the-lease",
        R.ACQUIRED_EVENT_TOO_EARLY,
        lambda w: _retime(
            w, FIRST_ACQUIRED,
            w.reclaims[0].lease_acquired_at - timedelta(milliseconds=1),
        ),
    ),
    # The answer to the stale renew.
    *[
        _case(f"status-{code}", R.STATUS_NOT_409, lambda w, c=code: _set(w, status=c))
        for code in (0, 200, 201, 404, 422, 500)
    ],
    _case(
        "body-is-the-message-of-LeaseNotFoundError",
        R.BODY_MISMATCH,
        lambda w: _set(
            w, body='{"detail":"' + str(LeaseNotFoundError(w.lease_id)) + '"}'
        ),
    ),
    _case(
        "body-names-a-worker-chosen-by-the-caller",
        R.BODY_MISMATCH,
        lambda w: _set(w, body=_expected_body(WorkerId.new())),
    ),
    _case("body-empty", R.BODY_MISMATCH, lambda w: _set(w, body="")),
    _case(
        "body-pretty-printed",
        R.BODY_MISMATCH,
        lambda w: _set(
            w, body='{"detail": "' + str(NoActiveLeaseError(w.worker_id)) + '"}'
        ),
    ),
    _case(
        "body-with-an-extra-key",
        R.BODY_MISMATCH,
        lambda w: _set(
            w,
            body='{"detail":"'
            + str(NoActiveLeaseError(w.worker_id))
            + '","extra":"x"}',
        ),
    ),
    _case(
        "body-with-a-trailing-newline",
        R.BODY_MISMATCH,
        lambda w: _set(w, body=_expected_body(w.worker_id) + "\n"),
    ),
    _case(
        "body-is-the-bare-message",
        R.BODY_MISMATCH,
        lambda w: _set(w, body=str(NoActiveLeaseError(w.worker_id))),
    ),
    # The times that the entity refuses.
    _case(
        "refusal-before-the-job-completed",
        R.TIMES_INCONSISTENT,
        lambda w: _set_refusal(
            w,
            refused_at=w.events[COMPLETED_AT].occurred_at - timedelta(milliseconds=1),
        ),
    ),
    _case(
        "lease-never-renewed",
        R.TIMES_INCONSISTENT,
        lambda w: _set_reclaim(
            w,
            lease_expires_at=w.reclaims[0].lease_acquired_at + DEFAULT_LEASE_DURATION,
        ),
    ),
]

# Changes that must not stop a consistent run from being recorded.
STILL_RECORDED = [
    pytest.param(
        lambda w: [
            _extra(w, name, seconds=seconds)
            for name, seconds in (("JobScheduled", 3), ("WorkerAssigned", 5), ("LeaseReleased", 9))
        ],
        id="events-of-other-types-between-the-named-ones",
    ),
    pytest.param(
        lambda w: [
            _extra(w, name, "Worker", 4)
            for name in (CREATED, ACQUIRED, RECLAIMED, COMPLETED)
        ],
        id="named-types-of-another-aggregate-type",
    ),
    pytest.param(
        lambda w: _retime(w, RECLAIMED_AT, w.reclaims[0].reclaimed_at),
        id="JobReclaimed-at-the-time-of-the-reclaim-record",
    ),
    pytest.param(
        lambda w: _retime(w, FIRST_ACQUIRED, w.reclaims[0].lease_acquired_at),
        id="first-LeaseAcquired-at-the-time-of-the-lease",
    ),
    pytest.param(lambda w: w.events.reverse(), id="events-saved-in-reverse-order"),
    pytest.param(
        lambda w: w.events.extend(
            replace(e, id=EventId.new(), aggregate_id=str(JobId.new()))
            for e in list(w.events)
        ),
        id="the-same-events-of-another-job",
    ),
    pytest.param(
        lambda w: w.events.extend(
            replace(e, id=EventId.new(), tenant_id=TenantId.new())
            for e in list(w.events)
        ),
        id="the-same-events-of-another-tenant",
    ),
]


@pytest.mark.parametrize(("change", "reason"), REJECTIONS)
def test_a_run_that_breaks_one_rule_is_rejected_with_its_reason_and_not_recorded(
    change: Change, reason: ScenarioRunRejectionReason
) -> None:
    world = _world()
    change(world)

    with pytest.raises(ScenarioRunRejected) as caught:
        _call(_service(world), world)

    assert caught.value.reason is reason
    assert _nothing_recorded(world)


@pytest.mark.parametrize("change", STILL_RECORDED)
def test_a_change_that_breaks_no_rule_still_records_the_run(change: Change) -> None:
    world = _world()
    change(world)

    run = _call(_service(world), world)

    assert world.scenario_runs.get_for_job(world.job_id, world.tenant_id) == run


@pytest.mark.parametrize("reverse", [False, True], ids=["in-order", "reversed"])
@pytest.mark.parametrize("first_index", [0, 1, 2, 3])
def test_two_named_events_at_the_same_time_are_rejected_whatever_the_saved_order(
    first_index: int, reverse: bool
) -> None:
    world = _world()
    _retime(world, first_index + 1, world.events[first_index].occurred_at)
    if reverse:
        world.events.reverse()

    with pytest.raises(ScenarioRunRejected) as caught:
        _call(_service(world), world)

    assert caught.value.reason is R.EVENTS_TIED
    assert _nothing_recorded(world)


def test_an_event_of_another_type_at_the_time_of_a_named_event_is_not_a_tie() -> None:
    world = _world()
    world.events.append(
        _event(
            world.job_id, world.tenant_id, "JobScheduled",
            world.events[FIRST_ACQUIRED].occurred_at,
        )
    )

    run = _call(_service(world), world)

    assert run.job_id == world.job_id


def test_times_in_the_future_are_rejected_as_inconsistent_and_not_recorded() -> None:
    world = _world(offset=timedelta(hours=1))

    with pytest.raises(ScenarioRunRejected) as caught:
        _call(_service(world), world)

    assert caught.value.reason is R.TIMES_INCONSISTENT
    assert _nothing_recorded(world)


def test_a_consistent_run_is_recorded_with_every_time_taken_from_a_row() -> None:
    world = _world()
    reclaim = world.reclaims[0]
    refusal = world.refusals[0]
    before = datetime.now(UTC)

    run = _call(_service(world), world)

    after = datetime.now(UTC)
    assert run.tenant_id == world.tenant_id
    assert run.job_id == world.job_id
    assert run.lease_id == reclaim.lease_id
    assert run.lease_length_seconds == int(DEFAULT_LEASE_DURATION.total_seconds())
    assert run.job_created_at == world.events[0].occurred_at
    assert run.lease_acquired_at == reclaim.lease_acquired_at
    assert run.lease_expires_at == reclaim.lease_expires_at
    assert run.last_renewed_at == reclaim.lease_expires_at - DEFAULT_LEASE_DURATION
    assert run.reclaimed_at == reclaim.reclaimed_at
    assert run.second_lease_acquired_at == world.events[SECOND_ACQUIRED].occurred_at
    assert run.completed_at == world.events[COMPLETED_AT].occurred_at
    assert run.refused_at == refusal.refused_at
    assert run.stale_renew_status == 409
    assert run.stale_renew_body == _expected_body(world.worker_id)
    assert before <= run.recorded_at <= after
    assert world.scenario_runs.get_for_job(world.job_id, world.tenant_id) == run


def test_a_second_call_returns_the_first_record_and_writes_nothing_new() -> None:
    world = _world()
    service = _service(world)

    first = _call(service, world)
    second = _call(service, world)

    assert second == first
    assert world.scenario_runs.list_recent(world.tenant_id, 10) == [first]


def test_a_second_call_is_checked_like_the_first() -> None:
    world = _world()
    service = _service(world)
    first = _call(service, world)

    with pytest.raises(ScenarioRunRejected) as caught:
        _call(service, world, stale_renew_body='{"detail":"x"}')

    assert caught.value.reason is R.BODY_MISMATCH
    assert world.scenario_runs.list_recent(world.tenant_id, 10) == [first]


def test_a_job_of_another_tenant_is_rejected_exactly_like_a_missing_job() -> None:
    missing = _world()
    missing.jobs.clear()
    other = _world()
    _set_job(other, JobStatus.COMPLETED, TenantId.new())
    errors = []

    for world in (missing, other):
        with pytest.raises(ScenarioRunRejected) as caught:
            _call(_service(world), world)
        errors.append(caught.value)

    assert errors[0].reason is errors[1].reason is R.NOT_FOUND
    assert str(errors[0]) == str(errors[1])


def test_a_caller_of_another_tenant_cannot_record_the_run() -> None:
    world = _world()
    other = TenantId.new()

    with pytest.raises(ScenarioRunRejected) as caught:
        _call(_service(world), world, tenant_id=other)

    assert caught.value.reason is R.NOT_FOUND
    assert _nothing_recorded(world)
    assert world.scenario_runs.list_recent(other, 10) == []


class _NoCrossTenantJobs(InMemoryJobRepository):
    def get_by_id_across_tenants(self, job_id: JobId) -> Job | None:
        raise AssertionError("the job must be read in the tenant of the key")

    def list_across_tenants(self) -> list[Job]:
        raise AssertionError("the jobs must be read in the tenant of the key")


def test_the_job_is_read_in_the_tenant_of_the_key_only() -> None:
    world = _world()

    run = _call(_service(world, job_repository=_NoCrossTenantJobs()), world)

    assert run.job_id == world.job_id


class _FailingEvents(InMemoryEventRepository):
    def list_by_aggregate(self, aggregate_id: str, tenant_id: TenantId) -> list[Event]:
        raise RuntimeError("database down")


def test_a_failed_read_is_raised_and_nothing_is_recorded() -> None:
    world = _world()

    with pytest.raises(RuntimeError, match="database down"):
        _call(_service(world, event_repository=_FailingEvents()), world)

    assert _nothing_recorded(world)


def test_the_service_takes_only_the_tenant_the_job_the_lease_and_the_answer() -> None:
    parameters = inspect.signature(RecordScenarioRunService.record).parameters

    assert set(parameters) - {"self"} == {
        "tenant_id",
        "job_id",
        "lease_id",
        "stale_renew_status",
        "stale_renew_body",
    }
    assert all(
        parameters[name].kind is inspect.Parameter.KEYWORD_ONLY
        for name in parameters
        if name != "self"
    )


def test_the_lease_length_is_pinned_to_thirty_seconds() -> None:
    assert DEFAULT_LEASE_DURATION == timedelta(seconds=30), (
        "DEFAULT_LEASE_DURATION changed. A scenario run takes its lease "
        "length from this constant at the time it is recorded, because the "
        "rows do not hold it (ADR 0114). Runs must be recorded under the "
        "same code that ran them, so change this only with a new ADR entry."
    )


class _ReclaimsThatIgnoreTheTenant(InMemoryLeaseReclaimRepository):
    def __init__(self, record: LeaseReclaim) -> None:
        super().__init__()
        self._record = record

    def get_by_lease_id(self, lease_id: UUID, tenant_id: TenantId) -> LeaseReclaim | None:
        return self._record


class _RefusalsThatIgnoreTheTenant(InMemoryLeaseRefusalRepository):
    def __init__(self, records: list[LeaseRefusal]) -> None:
        super().__init__()
        self._records = records

    def list_for_lease(self, lease_id: UUID, tenant_id: TenantId) -> list[LeaseRefusal]:
        return list(self._records)


class _EventsThatIgnoreTheirFilters(InMemoryEventRepository):
    def __init__(self, records: list[Event]) -> None:
        super().__init__()
        self._records = records

    def list_by_aggregate(self, aggregate_id: str, tenant_id: TenantId) -> list[Event]:
        return list(self._records)


def _service_with(world: _World, **repositories: Any) -> RecordScenarioRunService:
    service = _service(world)
    for name, repository in repositories.items():
        setattr(service, f"_{name}", repository)
    return service


def test_a_reclaim_record_of_another_tenant_is_rejected_whatever_the_repository_returns() -> None:
    world = _world()
    foreign = replace(world.reclaims[0], tenant_id=TenantId.new())
    service = _service_with(
        world, lease_reclaim_repository=_ReclaimsThatIgnoreTheTenant(foreign)
    )

    with pytest.raises(ScenarioRunRejected) as caught:
        _call(service, world)

    assert caught.value.reason is R.NO_RECLAIM
    assert _nothing_recorded(world)


def test_a_refusal_of_another_tenant_is_rejected_whatever_the_repository_returns() -> None:
    world = _world()
    foreign = replace(world.refusals[0], tenant_id=TenantId.new())
    service = _service_with(
        world, lease_refusal_repository=_RefusalsThatIgnoreTheTenant([foreign])
    )

    with pytest.raises(ScenarioRunRejected) as caught:
        _call(service, world)

    assert caught.value.reason is R.NO_REFUSAL
    assert _nothing_recorded(world)


def test_a_refusal_of_another_tenant_listed_first_does_not_hide_the_right_one() -> None:
    world = _world()
    foreign = replace(world.refusals[0], tenant_id=TenantId.new(), worker_id=WorkerId.new())
    service = _service_with(
        world,
        lease_refusal_repository=_RefusalsThatIgnoreTheTenant([foreign, world.refusals[0]]),
    )

    run = _call(service, world)

    assert run.refused_at == world.refusals[0].refused_at


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(
            lambda e: replace(e, tenant_id=TenantId.new()), id="another-tenant"
        ),
        pytest.param(
            lambda e: replace(e, aggregate_id=str(JobId.new())), id="another-aggregate-id"
        ),
        pytest.param(
            lambda e: replace(e, aggregate_type="Worker"), id="another-aggregate-type"
        ),
    ],
)
def test_events_that_are_not_of_this_job_are_not_counted_whatever_the_repository_returns(
    change: Callable[[Event], Event],
) -> None:
    world = _world()
    extra = [change(event) for event in world.events]
    service = _service_with(
        world,
        event_repository=_EventsThatIgnoreTheirFilters(world.events + extra),
    )

    run = _call(service, world)

    assert run.job_id == world.job_id
    assert run.completed_at == world.events[COMPLETED_AT].occurred_at


# Slice 4, rule 1: the service reports whether this call created the record.


def _call_result(
    service: RecordScenarioRunService,
    world: _World,
    **overrides: Any,
) -> Any:
    arguments: dict[str, Any] = {
        "tenant_id": world.tenant_id,
        "job_id": world.job_id,
        "lease_id": world.lease_id,
        "stale_renew_status": world.status,
        "stale_renew_body": world.body,
    }
    arguments.update(overrides)
    return service.record(**arguments)


class _ReadsMeetAtABarrier(InMemoryScenarioRunRepository):
    """Holds each thread after its first read until both threads have read."""

    def __init__(self) -> None:
        super().__init__()
        self._barrier = threading.Barrier(2, timeout=5)
        self._seen = threading.local()

    def get_for_job(
        self,
        job_id: JobId,
        tenant_id: TenantId,
    ) -> ScenarioRun | None:
        found = super().get_for_job(job_id, tenant_id)
        if not getattr(self._seen, "waited", False):
            self._seen.waited = True
            self._barrier.wait()
        return found


def test_a_first_call_reports_that_it_created_the_record() -> None:
    world = _world()

    result = _call_result(_service(world), world)

    assert result.created is True
    assert result.run == world.scenario_runs.get_for_job(world.job_id, world.tenant_id)


def test_a_valid_repeat_reports_that_it_created_nothing_and_carries_the_first_record() -> None:
    world = _world()
    service = _service(world)

    first = _call_result(service, world)
    second = _call_result(service, world)

    assert first.created is True
    assert second.created is False
    assert second.run == first.run


def test_the_result_is_a_frozen_pair_of_the_run_and_the_created_flag() -> None:
    world = _world()

    result = _call_result(_service(world), world)

    assert is_dataclass(result)
    assert [item.name for item in fields(result)] == ["run", "created"]
    with pytest.raises(FrozenInstanceError):
        result.created = False


def test_two_calls_at_once_record_one_run_and_only_one_reports_created() -> None:
    world = _world()
    world.scenario_runs = _ReadsMeetAtABarrier()
    service = _service(world)
    results: list[Any] = []
    errors: list[Exception] = []

    def call() -> None:
        try:
            results.append(_call_result(service, world))
        except Exception as error:
            errors.append(error)

    threads = [threading.Thread(target=call) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert len(results) == 2
    assert [result.created for result in results].count(True) == 1
    assert results[0].run == results[1].run
    assert world.scenario_runs.list_recent(
        tenant_id=world.tenant_id,
        limit=10,
    ) == [results[0].run]
