"""
ADR 0130 slice 2b: a start writes RUNNING only over the SCHEDULED job it
read. A start refused because the job was cancelled gives up the
assignment: its own lease, then the worker, then the node capacity through
the capacity token. When recovery took the lease first, recovery owns the
cleanup and the start does none of it.
"""

from __future__ import annotations

import copy
from datetime import timedelta

import pytest
from psycopg_pool import ConnectionPool

from app.application.services.cancel_job_service import CancelJobService
from app.application.services.job_execution_service import (
    JobExecutionService,
)
from app.application.services.job_execution_support import reclaim_job
from app.application.services.record_job_events_service import (
    RecordJobEventsService,
)
from app.application.services.release_lease_service import (
    ReleaseLeaseService,
)
from app.application.services.renew_lease_service import RenewLeaseService
from app.application.services.start_job_service import StartJobService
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

CAPACITY = ResourceRequirements(cpu_cores=8, memory_mib=16384, vram_mib=0)
JOB = ResourceRequirements(cpu_cores=1, memory_mib=512, vram_mib=0)
OTHER = ResourceRequirements(cpu_cores=2, memory_mib=1024, vram_mib=0)
# The node while the job and the other allocation both hold their share.
HELD = ResourceRequirements(cpu_cores=5, memory_mib=14848, vram_mib=0)
# The node after one credit for the job. The other allocation still holds
# its share, so a second credit cannot hide behind the cap (ADR 0092).
ONE_CREDIT = ResourceRequirements(cpu_cores=6, memory_mib=15360, vram_mib=0)

# Workers are stored in memory and in Postgres. Postgres rebuilds a
# worker's job from the jobs row on every read; the in-memory repository
# hands back the stored objects.
BACKENDS = ("in_memory", "postgres")


class _World:
    pass


def _world(backend, request):
    """
    One node, one job assigned to it, one worker holding the job and the
    lease for it, as AssignWorkerService leaves them. The job repository
    has a hook that runs once, just before the first write that stores a
    RUNNING job: the point between the start's read and its write.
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
        before_running_write = None

        def _before(self, job):
            if (
                job.status == JobStatus.RUNNING
                and self.before_running_write is not None
            ):
                hook, self.before_running_write = self.before_running_write, None
                hook()

        def save(self, job):
            self._before(job)
            super().save(job)

        def save_if_unchanged(self, job, expected):
            self._before(job)
            return super().save_if_unchanged(job, expected)

    jobs = Jobs(*args)
    node = make_node(capacity=CAPACITY)
    node.allocate(JOB)
    node.allocate(OTHER)
    nodes.save(node)
    job = make_job(resources=JOB)
    job.queue()
    job.assign_to(node.id)
    jobs.save(job)
    worker = make_worker(node=node)
    worker.ready()
    worker.accept(job)
    workers.save(worker)
    leases.save(
        Lease.create(
            worker_id=worker.id,
            job_id=job.id,
            tenant_id=worker.tenant_id,
            duration=timedelta(minutes=5),
        )
    )
    events = InMemoryEventRepository()

    w = _World()
    w.jobs, w.nodes, w.workers, w.leases = jobs, nodes, workers, leases
    w.node, w.job, w.worker = node, job, worker
    w.events = events
    w.record = RecordJobEventsService(event_repository=events)
    w.cancel = lambda: CancelJobService(jobs).execute(job.id, DEFAULT_TENANT_ID)
    return w


def _start(w):
    return StartJobService(
        worker_repository=w.workers,
        job_repository=w.jobs,
        lease_repository=w.leases,
        node_repository=w.nodes,
        record_job_events_service=w.record,
    ).execute(w.worker.id, w.job.id, DEFAULT_TENANT_ID)


class _MustNotRun(JobExecutionService):
    def execute(self, *args, **kwargs):
        raise AssertionError("the subprocess of a cancelled job was started")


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
        job_execution_service=_MustNotRun(),
        record_job_events_service=w.record,
    ).execute(w.worker.id)


def _cancel_and_lose_the_lease(w):
    # Recovery deleted the lease first (RecoverExpiredLeaseService's
    # delete_if_expired won), so recovery owns the cleanup.
    def hook():
        w.cancel()
        w.leases.delete(w.job.id, DEFAULT_TENANT_ID)

    return hook


def _event_types(w):
    return [event.event_type for event in w.events.list(DEFAULT_TENANT_ID)]


def _assert_given_up(w):
    assert w.leases.get_by_job_id(w.job.id, DEFAULT_TENANT_ID) is None
    worker = w.workers.get_by_id(w.worker.id, DEFAULT_TENANT_ID)
    assert worker is not None
    assert worker.status == WorkerStatus.IDLE
    assert worker.running_job is None
    node = w.nodes.get_by_id(w.node.id, DEFAULT_TENANT_ID)
    assert node is not None
    assert node.available == ONE_CREDIT
    job = w.jobs.get_by_id(w.job.id, DEFAULT_TENANT_ID)
    assert job is not None
    assert job.status == JobStatus.CANCELLED
    assert job.assigned_node_id is None
    assert _event_types(w) == ["JobCancelled"]


def _assert_left_to_recovery(w):
    node = w.nodes.get_by_id(w.node.id, DEFAULT_TENANT_ID)
    assert node is not None
    assert node.available == HELD
    worker = w.workers.get_by_id(w.worker.id, DEFAULT_TENANT_ID)
    assert worker is not None
    assert worker.status == WorkerStatus.BUSY
    assert worker.running_job is not None
    job = w.jobs.get_by_id(w.job.id, DEFAULT_TENANT_ID)
    assert job is not None
    assert job.status == JobStatus.CANCELLED
    assert job.assigned_node_id == w.node.id
    assert _event_types(w) == []

    # Recovery finishes its own cleanup, and the node is credited once.
    reclaim_job(
        job,
        w.node,
        lease_repository=w.leases,
        node_repository=w.nodes,
        job_repository=w.jobs,
        lease_already_deleted=True,
    )
    after = w.nodes.get_by_id(w.node.id, DEFAULT_TENANT_ID)
    assert after is not None
    assert after.available == ONE_CREDIT


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_start_service_refuses_a_job_cancelled_before_it_reads(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a job cancelled before the agent's start reads it is refused
    as cancelled (409), and the assignment is given up.
    """
    w = _world(backend, request)
    w.cancel()

    with pytest.raises(WorkerJobMismatchError, match="cancelled"):
        _start(w)

    _assert_given_up(w)


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_start_service_refuses_a_job_cancelled_before_it_writes(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a cancel that lands between the start's read and its write
    must not be written over with RUNNING. The start is refused as
    cancelled and the assignment is given up.
    """
    w = _world(backend, request)
    w.jobs.before_running_write = w.cancel

    with pytest.raises(WorkerJobMismatchError, match="cancelled"):
        _start(w)

    assert w.jobs.before_running_write is None, "the race point was never reached"
    _assert_given_up(w)


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_start_service_leaves_the_cleanup_to_recovery_that_took_the_lease(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: when recovery deleted the lease first, the refused start
    changes nothing, and recovery credits the node once.
    """
    w = _world(backend, request)
    w.jobs.before_running_write = _cancel_and_lose_the_lease(w)

    with pytest.raises(WorkerJobMismatchError, match="cancelled"):
        _start(w)

    assert w.jobs.before_running_write is None, "the race point was never reached"
    _assert_left_to_recovery(w)


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_worker_loop_does_not_run_a_job_cancelled_before_it_reads(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: the worker loop never starts the subprocess of a job
    cancelled before it read the job, and gives up the assignment.
    """
    w = _world(backend, request)
    w.cancel()

    _loop(w)

    _assert_given_up(w)


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_worker_loop_does_not_run_a_job_cancelled_before_it_writes(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a cancel that lands between the loop's read and its RUNNING
    write must not be written over, and the subprocess never starts.
    """
    w = _world(backend, request)
    w.jobs.before_running_write = w.cancel

    _loop(w)

    assert w.jobs.before_running_write is None, "the race point was never reached"
    _assert_given_up(w)


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_worker_loop_leaves_the_cleanup_to_recovery_that_took_the_lease(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: when recovery deleted the lease first, the loop changes
    nothing, never starts the subprocess, and recovery credits the node
    once.
    """
    w = _world(backend, request)
    w.jobs.before_running_write = _cancel_and_lose_the_lease(w)

    _loop(w)

    assert w.jobs.before_running_write is None, "the race point was never reached"
    _assert_left_to_recovery(w)


def _hand_the_job_to_another_worker(w):
    # The job was reclaimed and given to another worker. This worker's
    # view is stale.
    other_node = make_node(capacity=CAPACITY)
    w.nodes.save(other_node)
    other = make_worker(node=other_node)
    other.ready()
    w.workers.save(other)
    w.leases.delete(w.job.id, DEFAULT_TENANT_ID)
    w.leases.save(
        Lease.create(
            worker_id=other.id,
            job_id=w.job.id,
            tenant_id=other.tenant_id,
            duration=timedelta(minutes=5),
        )
    )
    return other


def _reclaim_behind_the_workers_back(w):
    # Recovery reclaimed the job. This worker's view is stale.
    reclaimed = copy.deepcopy(w.jobs.get_by_id(w.job.id, DEFAULT_TENANT_ID))
    reclaimed.reclaim()
    w.jobs.save(reclaimed)


def _assert_untouched(w, status):
    lease = w.leases.get_by_job_id(w.job.id, DEFAULT_TENANT_ID)
    assert lease is not None
    assert lease.worker_id == w.worker.id
    worker = w.workers.get_by_id(w.worker.id, DEFAULT_TENANT_ID)
    assert worker is not None
    assert worker.status == WorkerStatus.BUSY
    assert worker.running_job is not None
    node = w.nodes.get_by_id(w.node.id, DEFAULT_TENANT_ID)
    assert node is not None
    assert node.available == HELD
    job = w.jobs.get_by_id(w.job.id, DEFAULT_TENANT_ID)
    assert job is not None
    assert job.status == status
    assert _event_types(w) == []


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_start_service_does_not_give_up_another_workers_assignment(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a stale worker whose job is now leased to another worker is
    refused, and gives up nothing: the other worker's lease, the node
    capacity and the job stay as they are.
    """
    w = _world(backend, request)
    other = _hand_the_job_to_another_worker(w)
    w.cancel()

    with pytest.raises(WorkerJobMismatchError, match="cancelled"):
        _start(w)

    lease = w.leases.get_by_job_id(w.job.id, DEFAULT_TENANT_ID)
    assert lease is not None
    assert lease.worker_id == other.id
    node = w.nodes.get_by_id(w.node.id, DEFAULT_TENANT_ID)
    assert node is not None
    assert node.available == HELD
    job = w.jobs.get_by_id(w.job.id, DEFAULT_TENANT_ID)
    assert job is not None
    assert job.status == JobStatus.CANCELLED
    assert job.assigned_node_id == w.node.id
    assert _event_types(w) == []


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_start_service_refuses_a_job_it_can_no_longer_start(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a job changed in another way, here reclaimed by recovery, is
    refused as a mismatch, not as cancelled, and nothing is changed.
    """
    w = _world(backend, request)
    _reclaim_behind_the_workers_back(w)

    with pytest.raises(WorkerJobMismatchError) as refused:
        _start(w)

    assert "cancelled" not in str(refused.value)
    _assert_untouched(w, JobStatus.FAILED)


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_repeated_start_of_a_running_job_succeeds_without_a_second_write(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: an agent that retries a start whose answer was lost is not
    refused, and the job is not written a second time.
    """
    w = _world(backend, request)
    _start(w)
    first = w.jobs.get_by_id(w.job.id, DEFAULT_TENANT_ID)
    assert first is not None
    assert first.status == JobStatus.RUNNING

    worker = _start(w)

    assert worker.running_job is not None
    assert worker.running_job.id == w.job.id
    again = w.jobs.get_by_id(w.job.id, DEFAULT_TENANT_ID)
    assert again is not None
    assert again.status == JobStatus.RUNNING
    assert again.started_at == first.started_at


@pytest.mark.parametrize("backend", BACKENDS)
def test_the_worker_loop_leaves_a_job_it_no_longer_owns_alone(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a job changed in another way, here reclaimed by recovery, is
    not the loop's to touch. The loop changes nothing and never starts the
    subprocess.
    """
    w = _world(backend, request)
    _reclaim_behind_the_workers_back(w)

    _loop(w)

    _assert_untouched(w, JobStatus.FAILED)
