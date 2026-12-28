"""
ADR 0130 slice 5: an outcome is written over the job as stored, only while
it is still the assignment that ran, and never over a terminal job.

A cancel that landed during the run is kept: ADR 0029 lets a finished job
overwrite CANCELLING, so when the outcome's write is refused because the
job moved from RUNNING to CANCELLING, the outcome is written once more
over the CANCELLING job. Anything else, a job recovery reclaimed or
failed, or a later assignment, is left as stored and the outcome is not
stored. The node is credited only when the outcome's write lands.
"""

from __future__ import annotations

import copy
from datetime import timedelta
from types import SimpleNamespace

import pytest
from psycopg_pool import ConnectionPool

from app.application.services.job_execution_service import (
    JobExecutionService,
)
from app.application.services.record_job_events_service import (
    RecordJobEventsService,
)
from app.application.services.release_lease_service import (
    ReleaseLeaseService,
)
from app.application.services.renew_lease_service import RenewLeaseService
from app.application.services.report_job_outcome_service import (
    ReportJobOutcomeService,
)
from app.application.workers.worker_execution_loop import (
    WorkerExecutionLoop,
)
from app.domain.entities.lease import Lease
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.enums.job_status import JobStatus
from app.domain.enums.worker_status import WorkerStatus
from app.domain.exceptions.worker_job_mismatch_error import (
    WorkerJobMismatchError,
)
from app.domain.value_objects.resource_requirements import (
    ResourceRequirements,
)
from app.infrastructure.repositories.in_memory_event_repository import (
    InMemoryEventRepository,
)
from app.infrastructure.repositories.in_memory_job_repository import (
    InMemoryJobRepository,
)
from app.infrastructure.repositories.in_memory_lease_repository import (
    InMemoryLeaseRepository,
)
from app.infrastructure.repositories.in_memory_node_repository import (
    InMemoryNodeRepository,
)
from app.infrastructure.repositories.in_memory_worker_repository import (
    InMemoryWorkerRepository,
)
from app.infrastructure.repositories.postgres_job_repository import (
    PostgresJobRepository,
)
from app.infrastructure.repositories.postgres_lease_repository import (
    PostgresLeaseRepository,
)
from app.infrastructure.repositories.postgres_node_repository import (
    PostgresNodeRepository,
)
from app.infrastructure.repositories.postgres_worker_repository import (
    PostgresWorkerRepository,
)
from tests.support.jobs import make_job
from tests.support.nodes import make_node
from tests.support.workers import make_worker

T = DEFAULT_TENANT_ID
CAPACITY = ResourceRequirements(cpu_cores=8, memory_mib=16384, vram_mib=0)
JOB = ResourceRequirements(cpu_cores=1, memory_mib=512, vram_mib=0)
OTHER = ResourceRequirements(cpu_cores=2, memory_mib=1024, vram_mib=0)
# The node while the job and the other allocation both hold their share.
HELD = ResourceRequirements(cpu_cores=5, memory_mib=14848, vram_mib=0)
# The node after one credit for the job. The other allocation still holds
# its share, so a second credit cannot hide behind the cap (ADR 0092).
ONE_CREDIT = ResourceRequirements(cpu_cores=6, memory_mib=15360, vram_mib=0)

# The in-memory repository hands back the stored job; Postgres builds a
# new one on every read, and rebuilds a worker's job from the jobs row.
BACKENDS = ("in_memory", "postgres")


class _World:
    pass


def _world(backend, request, *, max_retries=1):
    """
    One node holding the job and another allocation, one worker running
    the job, and the worker's lease. w.snapshot is the running job as
    another writer read it. The job repository has a hook that runs once,
    just before the next job write: the point between the outcome's read
    and its write.
    """
    if backend == "in_memory":
        job_base, args = InMemoryJobRepository, ()
        nodes = InMemoryNodeRepository()
        workers = InMemoryWorkerRepository()
        leases = InMemoryLeaseRepository()
    else:
        pool = ConnectionPool(
            request.getfixturevalue("test_database_url"),
            min_size=1,
            max_size=5,
            open=True,
            kwargs={"autocommit": True},
        )
        request.addfinalizer(pool.close)
        with pool.connection() as conn:
            conn.execute("TRUNCATE leases, workers, jobs, nodes CASCADE")
        job_base, args = PostgresJobRepository, (pool,)
        nodes = PostgresNodeRepository(pool)
        workers = PostgresWorkerRepository(pool)
        leases = PostgresLeaseRepository(pool)

    class Jobs(job_base):
        before_write = None

        def _before(self):
            if self.before_write is not None:
                hook, self.before_write = self.before_write, None
                hook()

        def save(self, job):
            self._before()
            super().save(job)

        def save_if_unchanged(self, job, expected):
            self._before()
            return super().save_if_unchanged(job, expected)

    jobs = Jobs(*args)
    node = make_node(capacity=CAPACITY)
    node.allocate(JOB)
    node.allocate(OTHER)
    nodes.save(node)
    worker = make_worker(node=node)
    worker.ready()
    job = make_job(resources=JOB, max_retries=max_retries)
    job.queue()
    job.assign_to(node.id)
    worker.accept(job)
    worker.start()
    jobs.save(job)
    workers.save(worker)
    lease = Lease.create(
        worker_id=worker.id,
        job_id=job.id,
        tenant_id=T,
        duration=timedelta(minutes=5),
    )
    leases.save(lease)
    events = InMemoryEventRepository()

    w = _World()
    w.jobs, w.nodes, w.workers, w.leases = jobs, nodes, workers, leases
    w.node, w.job, w.worker, w.lease, w.events = node, job, worker, lease, events
    w.record = RecordJobEventsService(event_repository=events)
    w.snapshot = copy.deepcopy(jobs.get_by_id(job.id, T))
    return w


def _report(w):
    """
    The agent reports success through ReportJobOutcomeService. Returns the
    refusal it raised, or None.
    """
    service = ReportJobOutcomeService(
        worker_repository=w.workers,
        job_repository=w.jobs,
        node_repository=w.nodes,
        lease_repository=w.leases,
        release_lease_service=ReleaseLeaseService(
            lease_repository=w.leases,
            worker_repository=w.workers,
        ),
        record_job_events_service=w.record,
    )
    try:
        service.complete(w.worker.id, w.job.id, T, w.lease.id, exit_code=0)
    except WorkerJobMismatchError as refused:
        return refused
    return None


class _Succeeds(JobExecutionService):
    def execute(self, *args, **kwargs):
        return SimpleNamespace(cancelled=False, succeeded=True, exit_code=0)


def _loop(w):
    WorkerExecutionLoop(
        worker_repository=w.workers,
        job_repository=w.jobs,
        node_repository=w.nodes,
        lease_repository=w.leases,
        renew_lease_service=RenewLeaseService(lease_repository=w.leases),
        release_lease_service=ReleaseLeaseService(
            lease_repository=w.leases,
            worker_repository=w.workers,
        ),
        job_execution_service=_Succeeds(),
        record_job_events_service=w.record,
        renewal_interval_seconds=60,
    ).execute(w.worker.id)


def _save(w, state):
    w.jobs.save(copy.deepcopy(state))


def _cancel(w):
    # The cancel's write, from its own earlier read of the running job.
    state = copy.deepcopy(w.snapshot)
    state.request_cancellation()
    _save(w, state)


def _reclaim(w):
    # Recovery's reclaim and credit, from its own earlier read.
    state = copy.deepcopy(w.snapshot)
    state.reclaim()
    _save(w, state)
    w.nodes.release(w.node.id, T, JOB)


def _stored(w):
    job = w.jobs.get_by_id(w.job.id, T)
    assert job is not None
    return job


def _available(w):
    node = w.nodes.get_by_id(w.node.id, T)
    assert node is not None
    return node.available


def _events(w):
    return [event.event_type for event in w.events.list(T)]


def _assert_worker_free(w):
    worker = w.workers.get_by_id(w.worker.id, T)
    assert worker is not None
    assert worker.status == WorkerStatus.IDLE
    assert worker.running_job is None


def _assert_fired(w):
    assert w.jobs.before_write is None, "the race point was never reached"


@pytest.mark.parametrize("backend", BACKENDS)
def test_an_outcome_keeps_a_cancel_that_landed_first(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130 and ADR 0029: a cancel lands after the outcome read the job.
    The finished job overwrites CANCELLING, the cancel request is kept on
    the job, and the node is credited once.
    """
    w = _world(backend, request)
    w.jobs.before_write = lambda: _cancel(w)

    refused = _report(w)

    _assert_fired(w)
    stored = _stored(w)
    assert stored.status == JobStatus.COMPLETED
    assert stored.cancellation_requested_at is not None
    assert stored.exit_code == 0
    assert _available(w) == ONE_CREDIT
    assert _events(w) == ["JobCompleted"]
    _assert_worker_free(w)
    assert refused is None


@pytest.mark.parametrize("backend", BACKENDS)
def test_an_outcome_is_not_stored_over_a_job_recovery_reclaimed(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: recovery reclaimed the job and credited the node after the
    outcome read it. The outcome is not stored, the node is not credited
    again, and the agent is refused.
    """
    w = _world(backend, request)
    w.jobs.before_write = lambda: _reclaim(w)

    refused = _report(w)

    _assert_fired(w)
    stored = _stored(w)
    assert stored.status == JobStatus.QUEUED
    assert stored.retry_count == 1
    assert _available(w) == ONE_CREDIT
    assert _events(w) == []
    assert refused is not None


@pytest.mark.parametrize("backend", BACKENDS)
def test_an_outcome_is_not_stored_over_a_later_assignment(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: after the outcome read the job, recovery reclaimed it, and it
    was scheduled again, started and asked to cancel. Its status moved from
    RUNNING to CANCELLING, but the retry count shows it is a later
    assignment, so the outcome is not stored over it.
    """
    w = _world(backend, request)

    def later():
        state = copy.deepcopy(w.snapshot)
        state.reclaim()
        _save(w, state)
        w.nodes.release(w.node.id, T, JOB)
        state.assign_to(w.node.id)
        _save(w, state)
        assert w.nodes.allocate(w.node.id, T, JOB)
        state.start()
        _save(w, state)
        state.request_cancellation()
        _save(w, state)

    w.jobs.before_write = later

    refused = _report(w)

    _assert_fired(w)
    stored = _stored(w)
    assert stored.status == JobStatus.CANCELLING
    assert stored.retry_count == 1
    assert _available(w) == HELD
    assert _events(w) == []
    assert refused is not None


@pytest.mark.parametrize("backend", BACKENDS)
def test_an_outcome_stops_when_a_refused_job_did_not_move_forward(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a writer keeps changing the running job just before each of
    the outcome's writes, without moving it forward. The outcome is refused
    once and stops. Only RUNNING to CANCELLING earns a second write, which
    is what bounds the attempts.
    """
    w = _world(backend, request)
    fires = []

    def restart():
        fires.append(1)
        if len(fires) > 3:
            raise AssertionError("the outcome kept writing over a job that did not move forward")
        state = copy.deepcopy(w.snapshot)
        state.started_at = w.snapshot.started_at + timedelta(seconds=len(fires))
        _save(w, state)
        w.jobs.before_write = restart

    w.jobs.before_write = restart

    refused = _report(w)
    w.jobs.before_write = None

    stored = _stored(w)
    assert stored.status == JobStatus.RUNNING
    assert len(fires) == 1
    assert _available(w) == HELD
    assert _events(w) == []
    assert refused is not None


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_worker_loop_keeps_a_cancel_that_landed_first(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130 and ADR 0029: a cancel lands after the worker loop read the
    job and before its write. The finished job overwrites CANCELLING, the
    cancel request is kept, and the node is credited once.
    """
    w = _world(backend, request)
    w.jobs.before_write = lambda: _cancel(w)

    _loop(w)

    _assert_fired(w)
    stored = _stored(w)
    assert stored.status == JobStatus.COMPLETED
    assert stored.cancellation_requested_at is not None
    assert _available(w) == ONE_CREDIT
    assert _events(w) == ["JobCompleted"]
    _assert_worker_free(w)


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_worker_loop_stores_no_outcome_over_a_job_recovery_reclaimed(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: recovery reclaimed the job after the worker loop read it. The
    loop stores no outcome, credits nothing and records no event.
    """
    w = _world(backend, request)
    w.jobs.before_write = lambda: _reclaim(w)

    _loop(w)

    _assert_fired(w)
    stored = _stored(w)
    assert stored.status == JobStatus.QUEUED
    assert stored.retry_count == 1
    assert _available(w) == ONE_CREDIT
    assert _events(w) == []


@pytest.mark.parametrize("backend", BACKENDS)
def test_an_outcome_changes_nothing_before_its_write(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a reader just before the outcome's write still sees the
    RUNNING job. In memory the worker's job is the stored job, so the
    outcome must be applied to a copy.
    """
    w = _world(backend, request)
    seen = []
    w.jobs.before_write = lambda: seen.append(_stored(w).status)

    refused = _report(w)

    _assert_fired(w)
    assert seen == [JobStatus.RUNNING]
    assert _stored(w).status == JobStatus.COMPLETED
    assert _available(w) == ONE_CREDIT
    assert _events(w) == ["JobCompleted"]
    assert refused is None


@pytest.mark.parametrize("backend", BACKENDS)
def test_an_outcome_is_not_stored_over_a_job_recovery_failed(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: recovery failed the job, its retries exhausted, and credited
    the node before the outcome was reported. Nothing overwrites a
    terminal job: the outcome is not stored and the agent is refused.
    """
    w = _world(backend, request, max_retries=0)
    _reclaim(w)

    refused = _report(w)

    stored = _stored(w)
    assert stored.status == JobStatus.FAILED
    assert _available(w) == ONE_CREDIT
    assert _events(w) == []
    assert refused is not None
