"""
ADR 0130 slice 3: recovery writes a reclaimed job only over the job it read.

When the write is refused, recovery reads the job again and finishes the
reclaim only while the job is still the same assignment it took: no new
lease, the same node and retry count, and a status that only moved forward
from SCHEDULED to RUNNING to CANCELLING. Anything else belongs to another
writer and is left as that writer stored it.

Each race hooks the point just before recovery's job write. The other
writers start from their own earlier read, as they do in production; the
cancel is the real CancelJobService.
"""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from psycopg_pool import ConnectionPool

from app.application.reconciliation.recover_expired_lease_service import (
    RecoverExpiredLeaseService,
)
from app.application.services.cancel_job_service import CancelJobService
from app.application.services.job_execution_support import reclaim_job
from app.application.services.record_job_events_service import (
    RecordJobEventsService,
)
from app.domain.entities.lease import Lease
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.enums.job_status import JobStatus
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
# A second node holding only the job.
JOB_ONLY = ResourceRequirements(cpu_cores=7, memory_mib=15872, vram_mib=0)

# The in-memory repository hands back the stored job; Postgres builds a
# new one on every read.
BACKENDS = ("in_memory", "postgres")


class _World:
    pass


def _world(backend, request, *, started):
    """
    One node holding the job and another allocation, one worker that
    accepted the job, and the job SCHEDULED or RUNNING on the node. No
    lease: recovery has already deleted it. w.read is recovery's read of
    the job; w.snapshot is the same state as another writer read it.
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
    job = make_job(resources=JOB, max_retries=1)
    job.queue()
    job.assign_to(node.id)
    worker.accept(job)
    if started:
        worker.start()
    jobs.save(job)
    workers.save(worker)
    events = InMemoryEventRepository()

    w = _World()
    w.jobs, w.nodes, w.workers, w.leases = jobs, nodes, workers, leases
    w.node, w.job, w.worker, w.events = node, job, worker, events
    w.read = jobs.get_by_id(job.id, T)
    w.snapshot = copy.deepcopy(w.read)
    w.cancel = lambda: CancelJobService(jobs).execute(job.id, T)
    return w


def _reclaim(w, job):
    return reclaim_job(
        job,
        w.node,
        lease_repository=w.leases,
        node_repository=w.nodes,
        job_repository=w.jobs,
        lease_already_deleted=True,
    )


def _save(w, state):
    w.jobs.save(copy.deepcopy(state))


def _unschedule(w, state):
    # The scheduler's unschedule, which returns the capacity it allocated.
    state.unschedule()
    _save(w, state)
    w.nodes.release(w.node.id, T, JOB)


def _schedule_on(w, state, node):
    state.assign_to(node.id)
    _save(w, state)
    assert w.nodes.allocate(node.id, T, JOB)


def _new_lease(w):
    w.leases.save(
        Lease.create(
            worker_id=w.worker.id,
            job_id=w.job.id,
            tenant_id=T,
            duration=timedelta(minutes=5),
        )
    )


def _stored(w):
    job = w.jobs.get_by_id(w.job.id, T)
    assert job is not None
    return job


def _available(w, node=None):
    stored = w.nodes.get_by_id((node or w.node).id, T)
    assert stored is not None
    return stored.available


def _assert_fired(w):
    assert w.jobs.before_write is None, "the race point was never reached"


@pytest.mark.parametrize("backend", BACKENDS)
def test_recovery_does_not_write_over_an_outcome_that_landed_first(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: the worker's outcome landed after recovery read the running
    job. Recovery must not write QUEUED over COMPLETED, and the node is
    credited once, by the outcome.
    """
    w = _world(backend, request, started=True)

    def outcome():
        done = copy.deepcopy(w.snapshot)
        done.complete(exit_code=0)
        _save(w, done)
        w.nodes.release(w.node.id, T, JOB)

    w.jobs.before_write = outcome

    result = _reclaim(w, w.read)

    _assert_fired(w)
    assert result is False
    assert _stored(w).status == JobStatus.COMPLETED
    assert _stored(w).retry_count == 0
    assert _available(w) == ONE_CREDIT


@pytest.mark.parametrize("backend", BACKENDS)
def test_recovery_finishes_a_cancel_that_landed_on_a_running_job(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a cancel moved the running job to CANCELLING after recovery
    read it. Recovery finishes the job as CANCELLED, consumes no retry,
    credits the node once, and hands the caller the job as stored.
    """
    w = _world(backend, request, started=True)
    w.jobs.before_write = w.cancel

    result = _reclaim(w, w.read)

    _assert_fired(w)
    assert result is True
    stored = _stored(w)
    assert stored.status == JobStatus.CANCELLED
    assert stored.retry_count == 0
    assert stored.assigned_node_id is None
    assert _available(w) == ONE_CREDIT
    assert w.read.status == JobStatus.CANCELLED


@pytest.mark.parametrize("backend", BACKENDS)
def test_recovery_returns_the_capacity_of_a_job_cancelled_before_it_started(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a cancel moved the scheduled job to CANCELLED after recovery
    read it. Recovery must not write QUEUED over it, and returns the
    capacity once through the capacity token.
    """
    w = _world(backend, request, started=False)
    w.jobs.before_write = w.cancel

    result = _reclaim(w, w.read)

    _assert_fired(w)
    assert result is False
    stored = _stored(w)
    assert stored.status == JobStatus.CANCELLED
    assert stored.retry_count == 0
    assert stored.assigned_node_id is None
    assert _available(w) == ONE_CREDIT


@pytest.mark.parametrize("backend", BACKENDS)
def test_two_recoveries_of_one_job_reclaim_it_once(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: two recovery paths read the same running job, and the other
    one reclaims it first. One retry is consumed and the node is credited
    once.
    """
    w = _world(backend, request, started=True)
    w.jobs.before_write = lambda: _reclaim(w, copy.deepcopy(w.snapshot))

    result = _reclaim(w, w.read)

    _assert_fired(w)
    assert result is False
    stored = _stored(w)
    assert stored.status == JobStatus.QUEUED
    assert stored.retry_count == 1
    assert stored.assigned_node_id is None
    assert _available(w) == ONE_CREDIT


@pytest.mark.parametrize("backend", BACKENDS)
def test_recovery_leaves_a_new_assignment_that_holds_a_lease(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: after recovery read the scheduled job, it was unscheduled,
    scheduled again on the same node, leased and started. The retry count
    and the node are unchanged; only the new lease shows it is a new
    assignment, and recovery leaves it.
    """
    w = _world(backend, request, started=False)

    def again():
        state = copy.deepcopy(w.snapshot)
        _unschedule(w, state)
        _schedule_on(w, state, w.node)
        _new_lease(w)
        state.start()
        _save(w, state)

    w.jobs.before_write = again

    result = _reclaim(w, w.read)

    _assert_fired(w)
    assert result is False
    stored = _stored(w)
    assert stored.status == JobStatus.RUNNING
    assert stored.retry_count == 0
    assert stored.assigned_node_id == w.node.id
    assert w.leases.get_by_job_id(w.job.id, T) is not None
    assert _available(w) == HELD


@pytest.mark.parametrize("backend", BACKENDS)
def test_recovery_leaves_a_later_assignment_of_the_job(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: after recovery read the running job, another recovery
    reclaimed it, and it was scheduled again on the same node, started and
    asked to cancel; that assignment's lease is already gone. Only the
    retry count shows it is a later assignment, and recovery leaves it.
    """
    w = _world(backend, request, started=True)

    def later():
        state = copy.deepcopy(w.snapshot)
        state.reclaim()
        _save(w, state)
        w.nodes.release(w.node.id, T, JOB)
        _schedule_on(w, state, w.node)
        state.start()
        _save(w, state)
        state.request_cancellation()
        _save(w, state)

    w.jobs.before_write = later

    result = _reclaim(w, w.read)

    _assert_fired(w)
    assert result is False
    stored = _stored(w)
    assert stored.status == JobStatus.CANCELLING
    assert stored.retry_count == 1
    assert stored.assigned_node_id == w.node.id
    assert _available(w) == HELD


@pytest.mark.parametrize("backend", BACKENDS)
def test_recovery_leaves_the_job_once_it_moved_to_another_node(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: after recovery read the scheduled job, it was unscheduled,
    scheduled on another node and started there, with no lease yet. Only
    the node shows it is a new assignment, and recovery leaves it.
    """
    w = _world(backend, request, started=False)
    other = make_node(capacity=CAPACITY)
    w.nodes.save(other)

    def moved():
        state = copy.deepcopy(w.snapshot)
        _unschedule(w, state)
        _schedule_on(w, state, other)
        state.start()
        _save(w, state)

    w.jobs.before_write = moved

    result = _reclaim(w, w.read)

    _assert_fired(w)
    assert result is False
    stored = _stored(w)
    assert stored.status == JobStatus.RUNNING
    assert stored.retry_count == 0
    assert stored.assigned_node_id == other.id
    assert _available(w) == ONE_CREDIT
    assert _available(w, other) == JOB_ONLY


@pytest.mark.parametrize("backend", BACKENDS)
def test_recovery_stops_when_a_refused_job_did_not_move_forward(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a writer keeps changing the running job just before each of
    recovery's writes, without moving it forward. Recovery is refused
    once, sees the job did not move forward, and stops. The forward rule
    is what bounds the loop; without it recovery writes again and again.
    """
    w = _world(backend, request, started=True)
    fires = []

    def restart():
        fires.append(1)
        if len(fires) > 3:
            raise AssertionError("recovery kept writing over a job that did not move forward")
        # The writer starts from its own earlier read, as every other
        # writer in this file does.
        state = copy.deepcopy(w.snapshot)
        state.started_at = w.snapshot.started_at + timedelta(seconds=len(fires))
        _save(w, state)
        w.jobs.before_write = restart

    w.jobs.before_write = restart

    result = _reclaim(w, w.read)
    w.jobs.before_write = None

    assert result is False
    assert len(fires) == 1
    stored = _stored(w)
    assert stored.status == JobStatus.RUNNING
    assert stored.retry_count == 0
    assert stored.assigned_node_id == w.node.id
    assert _available(w) == HELD


@pytest.mark.parametrize("backend", BACKENDS)
def test_recovery_does_not_credit_again_a_cancel_the_worker_confirmed(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: the worker confirmed a cancel and its outcome credited the
    node, leaving the job's node set. A job that went through CANCELLING
    no longer holds capacity, so recovery returns nothing.
    """
    w = _world(backend, request, started=True)
    confirmed = copy.deepcopy(w.snapshot)
    confirmed.request_cancellation()
    confirmed.confirm_cancelled(exit_code=-15)
    _save(w, confirmed)
    w.nodes.release(w.node.id, T, JOB)

    result = _reclaim(w, _stored(w))

    assert result is False
    assert _stored(w).status == JobStatus.CANCELLED
    assert _available(w) == ONE_CREDIT


@pytest.mark.parametrize("backend", BACKENDS)
def test_expired_lease_recovery_records_a_cancel_that_landed_first(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a cancel moved the running job to CANCELLING after expired
    lease recovery read it. The job ends CANCELLED and the event recorded
    is JobCancelled, taken from the job as stored, not JobReclaimed.
    """
    w = _world(backend, request, started=True)
    now = datetime.now(UTC)
    w.leases.save(
        Lease(
            id=uuid4(),
            worker_id=w.worker.id,
            job_id=w.job.id,
            tenant_id=T,
            acquired_at=now - timedelta(minutes=10),
            expires_at=now - timedelta(minutes=5),
        )
    )
    w.jobs.before_write = w.cancel

    RecoverExpiredLeaseService(
        worker_repository=w.workers,
        job_repository=w.jobs,
        lease_repository=w.leases,
        node_repository=w.nodes,
        record_job_events_service=RecordJobEventsService(
            event_repository=w.events,
        ),
    ).execute()

    _assert_fired(w)
    assert [e.event_type for e in w.events.list(T)] == ["JobCancelled"]
    stored = _stored(w)
    assert stored.status == JobStatus.CANCELLED
    assert stored.retry_count == 0
    assert stored.assigned_node_id is None
    assert _available(w) == ONE_CREDIT
