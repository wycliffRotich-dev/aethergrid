"""
ADR 0131: a RUNNING or CANCELLING job with no lease and no worker holding
it is reclaimed, but only once it has stayed so, unchanged, across two
passes at least the grace period apart. The reclaim is fenced against the
first sighting, so an outcome or a new assignment that lands meanwhile
wins, and the node is credited once.
"""

from __future__ import annotations

import copy
import logging
from datetime import UTC, datetime, timedelta

import pytest
from psycopg_pool import ConnectionPool

from app.application.reconciliation.recover_orphaned_job_service import (
    RecoverOrphanedJobService,
)
from app.application.services.cancel_job_service import CancelJobService
from app.application.services.job_execution_support import unschedule_job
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
GRACE = timedelta(seconds=30)
T0 = datetime(2026, 12, 28, 12, 0, 0, tzinfo=UTC)
CAPACITY = ResourceRequirements(cpu_cores=8, memory_mib=16384, vram_mib=0)
JOB = ResourceRequirements(cpu_cores=1, memory_mib=512, vram_mib=0)
OTHER = ResourceRequirements(cpu_cores=2, memory_mib=1024, vram_mib=0)
# The node while the job and the other allocation both hold their share.
HELD = ResourceRequirements(cpu_cores=5, memory_mib=14848, vram_mib=0)
# The node after one credit for the job (ADR 0092).
ONE_CREDIT = ResourceRequirements(cpu_cores=6, memory_mib=15360, vram_mib=0)

BACKENDS = ("in_memory", "postgres")


class _World:
    pass


def _world(backend, request, *, cancelling=False, held=False, scheduled=False, max_retries=1):
    """
    One node holding the job and another allocation, one worker, and the
    job RUNNING (or CANCELLING) on the node with no lease: the state an
    outcome leaves when it stops between releasing the lease and writing
    the job. With held, the worker still holds the job. The sweep is
    built once, with a clock the test moves.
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
    if held:
        worker.accept(job)
        worker.start()
    elif not scheduled:
        job.start()
    if cancelling:
        job.request_cancellation()
    jobs.save(job)
    workers.save(worker)
    events = InMemoryEventRepository()

    w = _World()
    w.jobs, w.nodes, w.workers, w.leases = jobs, nodes, workers, leases
    w.node, w.job, w.worker, w.events = node, job, worker, events
    w.clock = T0
    w.sweep = RecoverOrphanedJobService(
        job_repository=jobs,
        worker_repository=workers,
        lease_repository=leases,
        node_repository=nodes,
        record_job_events_service=RecordJobEventsService(event_repository=events),
        grace=GRACE,
        clock=lambda: w.clock,
    )
    return w


def _pass_at(w, seconds):
    w.clock = T0 + timedelta(seconds=seconds)
    w.sweep.execute()


def _save(w, state):
    w.jobs.save(copy.deepcopy(state))


def _outcome(w):
    # A late outcome's write and credit, from its own read.
    state = copy.deepcopy(_stored(w))
    state.complete(exit_code=0)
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


def _assert_untouched(w, status):
    stored = _stored(w)
    assert stored.status == status
    assert stored.retry_count == 0
    assert stored.assigned_node_id == w.node.id
    assert _available(w) == HELD
    assert _events(w) == []


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_stranded_running_job_is_reclaimed_on_a_later_pass(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0131: the first pass only records the orphan. A pass a grace
    period later reclaims it: a retry is used, the node is credited once,
    and JobReclaimed is recorded.
    """
    w = _world(backend, request)

    _pass_at(w, 0)
    _assert_untouched(w, JobStatus.RUNNING)

    _pass_at(w, 30)
    stored = _stored(w)
    assert stored.status == JobStatus.QUEUED
    assert stored.retry_count == 1
    assert stored.assigned_node_id is None
    assert _available(w) == ONE_CREDIT
    assert _events(w) == ["JobReclaimed"]


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_stranded_cancelling_job_ends_cancelled(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0131 and ADR 0031: a stranded CANCELLING job is finished as
    CANCELLED with no retry used, and JobCancelled is recorded.
    """
    w = _world(backend, request, cancelling=True)

    _pass_at(w, 0)
    _assert_untouched(w, JobStatus.CANCELLING)

    _pass_at(w, 30)
    stored = _stored(w)
    assert stored.status == JobStatus.CANCELLED
    assert stored.retry_count == 0
    assert stored.assigned_node_id is None
    assert _available(w) == ONE_CREDIT
    assert _events(w) == ["JobCancelled"]


@pytest.mark.parametrize("backend", BACKENDS)
def test_an_orphan_is_left_until_the_grace_period_has_passed(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0131: a second pass before the grace period has passed leaves the
    job as it is.
    """
    w = _world(backend, request)

    _pass_at(w, 0)
    _pass_at(w, 29)

    _assert_untouched(w, JobStatus.RUNNING)


@pytest.mark.parametrize("backend", BACKENDS)
def test_an_outcome_that_lands_between_passes_is_left_alone(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0131: the late outcome lands after the first pass. The job is
    finished, so later passes leave it, and the node is credited once.
    """
    w = _world(backend, request)

    _pass_at(w, 0)
    _outcome(w)
    _pass_at(w, 30)
    _pass_at(w, 60)

    assert _stored(w).status == JobStatus.COMPLETED
    assert _available(w) == ONE_CREDIT
    assert _events(w) == []


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_job_that_changed_between_passes_starts_its_grace_period_again(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0131: a cancel lands after the first pass. The job changed, so the
    second pass starts its grace period again and leaves it; a pass a
    grace period after that finishes it as CANCELLED.
    """
    w = _world(backend, request)

    _pass_at(w, 0)
    CancelJobService(w.jobs).execute(w.job.id, T)
    _pass_at(w, 30)
    _assert_untouched(w, JobStatus.CANCELLING)

    _pass_at(w, 60)
    assert _stored(w).status == JobStatus.CANCELLED
    assert _available(w) == ONE_CREDIT
    assert _events(w) == ["JobCancelled"]


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_job_a_worker_holds_is_never_an_orphan(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0131: a job a worker still holds is offline-node recovery's to
    judge, not the sweep's, even without a lease.
    """
    w = _world(backend, request, held=True)

    _pass_at(w, 0)
    _pass_at(w, 30)
    _pass_at(w, 60)

    _assert_untouched(w, JobStatus.RUNNING)


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_job_with_a_lease_is_never_an_orphan(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0131: a job with a lease is expired-lease recovery's to judge, not
    the sweep's.
    """
    w = _world(backend, request)
    w.leases.save(
        Lease.create(
            worker_id=w.worker.id,
            job_id=w.job.id,
            tenant_id=T,
            duration=timedelta(minutes=5),
        )
    )

    _pass_at(w, 0)
    _pass_at(w, 30)
    _pass_at(w, 60)

    _assert_untouched(w, JobStatus.RUNNING)


@pytest.mark.parametrize("backend", BACKENDS)
def test_an_outcome_that_lands_during_the_reclaim_wins(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0131 and ADR 0130: the late outcome lands just before the sweep's
    reclaim write. The reclaim is refused, the job stays COMPLETED, the
    node is credited once, and the sweep records nothing.
    """
    w = _world(backend, request)

    _pass_at(w, 0)
    w.jobs.before_write = lambda: _outcome(w)
    _pass_at(w, 30)

    assert w.jobs.before_write is None, "the race point was never reached"
    assert _stored(w).status == JobStatus.COMPLETED
    assert _available(w) == ONE_CREDIT
    assert _events(w) == []


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_stranded_scheduled_job_is_unscheduled_with_no_retry_used(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0131 slice 2: a SCHEDULED job that no lease and no worker hold
    never ran. A pass a grace period after the first sighting returns it to
    the queue with no retry used, even with no retries left, clears its
    node, returns its capacity once and records JobUnscheduled.
    """
    w = _world(backend, request, scheduled=True, max_retries=0)

    _pass_at(w, 0)
    _assert_untouched(w, JobStatus.SCHEDULED)

    _pass_at(w, 30)
    stored = _stored(w)
    assert stored.status == JobStatus.QUEUED
    assert stored.retry_count == 0
    assert stored.assigned_node_id is None
    assert _available(w) == ONE_CREDIT
    assert _events(w) == ["JobUnscheduled"]


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_cancel_during_the_unschedule_returns_the_capacity_once(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0131 slice 2 and ADR 0130: a cancel lands just before the sweep's
    unschedule write. The unschedule is refused, the job stays CANCELLED,
    its capacity goes back once through the capacity token, and the sweep
    records nothing.
    """
    w = _world(backend, request, scheduled=True)

    _pass_at(w, 0)
    w.jobs.before_write = lambda: CancelJobService(w.jobs).execute(w.job.id, T)
    _pass_at(w, 30)

    assert w.jobs.before_write is None, "the race point was never reached"
    stored = _stored(w)
    assert stored.status == JobStatus.CANCELLED
    assert stored.assigned_node_id is None
    assert _available(w) == ONE_CREDIT
    assert _events(w) == []


def _schedule_again(w):
    # The scheduler found no idle worker and unscheduled the job, then
    # scheduled it onto the same node on a later tick (ADR 0132).
    assert unschedule_job(
        _stored(w),
        w.node.id,
        job_repository=w.jobs,
        node_repository=w.nodes,
    ) is not None
    assert w.nodes.allocate(w.node.id, T, JOB)
    queued = copy.deepcopy(_stored(w))
    scheduled = copy.deepcopy(queued)
    scheduled.assign_to(w.node.id)
    assert w.jobs.save_if_unchanged(scheduled, queued)


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_job_scheduled_again_since_the_first_sighting_is_left_alone(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0132 and ADR 0131: the sweep saw the job SCHEDULED, and the
    scheduler then unscheduled it and scheduled it again onto the same node.
    Its lifecycle fields read as before, but it was scheduled a moment ago,
    not stranded for the grace period, so the sweep must leave it.
    """
    w = _world(backend, request, scheduled=True)

    _pass_at(w, 0)
    _schedule_again(w)
    assert _available(w) == HELD
    _pass_at(w, 30)

    assert _stored(w).status == JobStatus.SCHEDULED, (
        "the sweep unscheduled a job scheduled again since its first sighting"
    )
    assert _available(w) == HELD
    assert _events(w) == []


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_job_that_changed_and_changed_back_starts_its_grace_period_again(
    backend: str,
    request: pytest.FixtureRequest,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """
    ADR 0132 slice 2 and ADR 0131: the scheduler unscheduled a sighted job
    and scheduled it again on the same node. Its version moved, so at the
    next pass the sweep does not call it stranded, and its grace period runs
    from the change: a full grace period later it is unscheduled once.
    """
    w = _world(backend, request, scheduled=True)

    _pass_at(w, 0)
    _schedule_again(w)
    with caplog.at_level(
        logging.WARNING,
        logger="app.application.reconciliation.recover_orphaned_job_service",
    ):
        _pass_at(w, 30)

    assert "Unscheduling it" not in caplog.text, (
        "the sweep called a job stranded that changed since its sighting"
    )
    assert _stored(w).status == JobStatus.SCHEDULED

    _pass_at(w, 60)

    stored = _stored(w)
    assert stored.status == JobStatus.QUEUED, (
        "the grace period did not start again at the change"
    )
    assert stored.assigned_node_id is None
    assert _available(w) == ONE_CREDIT
    assert _events(w) == ["JobUnscheduled"]
