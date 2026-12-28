"""
ADR 0130 slice 4: a retry writes QUEUED only over the FAILED job it read.

A retry is a request about the failure it saw. When its write is refused,
another retry already handled that failure and the job has moved on, so
the job is returned as stored and is not retried a second time.
"""

from __future__ import annotations

import copy

import pytest
from psycopg_pool import ConnectionPool

from app.application.services.retry_job_service import RetryJobService
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.enums.job_status import JobStatus
from app.domain.value_objects.resource_requirements import (
    ResourceRequirements,
)
from app.infrastructure.repositories.in_memory_job_repository import (
    InMemoryJobRepository,
)
from app.infrastructure.repositories.in_memory_node_repository import (
    InMemoryNodeRepository,
)
from app.infrastructure.repositories.postgres_job_repository import (
    PostgresJobRepository,
)
from app.infrastructure.repositories.postgres_node_repository import (
    PostgresNodeRepository,
)
from tests.support.jobs import make_job
from tests.support.nodes import make_node

T = DEFAULT_TENANT_ID
CAPACITY = ResourceRequirements(cpu_cores=8, memory_mib=16384, vram_mib=0)
JOB = ResourceRequirements(cpu_cores=1, memory_mib=512, vram_mib=0)
# The node holding the job once, after the scheduler placed it again.
PLACED_ONCE = ResourceRequirements(cpu_cores=7, memory_mib=15872, vram_mib=0)

# The in-memory repository hands back the stored job; Postgres builds a
# new one on every read.
BACKENDS = ("in_memory", "postgres")


class _World:
    pass


def _world(backend, request):
    """
    One node with nothing allocated and one FAILED job with retries left,
    as a failed run leaves them: the outcome returned the capacity. The job
    repository has a hook that runs once, just before the next job write:
    the point between the retry's read and its write.
    """
    if backend == "in_memory":
        job_base, args = InMemoryJobRepository, ()
        nodes = InMemoryNodeRepository()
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
    nodes.save(node)
    job = make_job(resources=JOB, max_retries=2)
    job.queue()
    job.assign_to(node.id)
    job.start()
    job.fail(exit_code=1)
    jobs.save(job)

    w = _World()
    w.jobs, w.nodes, w.node, w.job = jobs, nodes, node, job
    w.retry = lambda: RetryJobService(jobs).execute(job.id, T)
    return w


def _save(w, state):
    w.jobs.save(copy.deepcopy(state))


def _stored(w):
    job = w.jobs.get_by_id(w.job.id, T)
    assert job is not None
    return job


def _available(w):
    node = w.nodes.get_by_id(w.node.id, T)
    assert node is not None
    return node.available


def _assert_fired(w):
    assert w.jobs.before_write is None, "the race point was never reached"


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_retry_does_not_requeue_a_job_another_retry_already_scheduled(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: two retries read the same failure. The other one lands first
    and the scheduler places the job on its node. The late retry must not
    write QUEUED over the scheduled job; it returns the job as stored.
    """
    w = _world(backend, request)

    def other_retry_then_scheduler():
        w.retry()
        state = copy.deepcopy(_stored(w))
        state.assign_to(w.node.id)
        _save(w, state)
        assert w.nodes.allocate(w.node.id, T, JOB)

    w.jobs.before_write = other_retry_then_scheduler

    result = w.retry()

    _assert_fired(w)
    assert result is not None
    assert result.status == JobStatus.SCHEDULED
    stored = _stored(w)
    assert stored.status == JobStatus.SCHEDULED
    assert stored.retry_count == 1
    assert stored.assigned_node_id == w.node.id
    assert _available(w) == PLACED_ONCE


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_retry_does_not_retry_again_a_job_that_failed_since(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: the other retry lands first, and the job runs and fails
    again. The late retry was about the earlier failure, so it must not
    requeue the new one and consume a second retry.
    """
    w = _world(backend, request)

    def other_retry_then_another_failure():
        w.retry()
        state = copy.deepcopy(_stored(w))
        state.assign_to(w.node.id)
        _save(w, state)
        state.start()
        _save(w, state)
        state.fail(exit_code=2)
        _save(w, state)

    w.jobs.before_write = other_retry_then_another_failure

    result = w.retry()

    _assert_fired(w)
    assert result is not None
    assert result.status == JobStatus.FAILED
    stored = _stored(w)
    assert stored.status == JobStatus.FAILED
    assert stored.retry_count == 1
    assert stored.exit_code == 2


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_retry_changes_nothing_before_its_write(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a reader just before the retry's write still sees the FAILED
    job as stored. In memory the job the retry read is the stored job, so
    the retry must be applied to a copy.
    """
    w = _world(backend, request)
    seen = []
    w.jobs.before_write = lambda: seen.append(
        (_stored(w).status, _stored(w).retry_count)
    )

    result = w.retry()

    _assert_fired(w)
    assert seen == [(JobStatus.FAILED, 0)]
    assert result is not None
    assert result.status == JobStatus.QUEUED
    assert result.retry_count == 1
    stored = _stored(w)
    assert stored.status == JobStatus.QUEUED
    assert stored.retry_count == 1
