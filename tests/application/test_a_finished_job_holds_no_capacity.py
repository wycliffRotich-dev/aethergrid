"""
ADR 0130: a finished job keeps its node as the record of where it ran, but
holds no capacity there. The outcome that finished it returned the capacity,
so no later path returns it a second time.

The capacity token refuses a completed or failed job outright: only a
cancelled job gives up its node through it. A job cancelled after a request
is refused quietly, because the outcome that confirmed the cancel already
credited the node.
"""

from __future__ import annotations

import pytest
from psycopg_pool import ConnectionPool

from app.application.services.job_execution_support import (
    reclaim_job,
    release_held_capacity,
)
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.enums.job_status import JobStatus
from app.domain.exceptions.invalid_job_transition import (
    InvalidJobTransition,
)
from app.domain.value_objects.resource_requirements import (
    ResourceRequirements,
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
from app.infrastructure.repositories.postgres_job_repository import (
    PostgresJobRepository,
)
from app.infrastructure.repositories.postgres_lease_repository import (
    PostgresLeaseRepository,
)
from app.infrastructure.repositories.postgres_node_repository import (
    PostgresNodeRepository,
)
from tests.support.jobs import make_job
from tests.support.nodes import make_node

T = DEFAULT_TENANT_ID
CAPACITY = ResourceRequirements(cpu_cores=8, memory_mib=16384, vram_mib=0)
JOB = ResourceRequirements(cpu_cores=1, memory_mib=512, vram_mib=0)
OTHER = ResourceRequirements(cpu_cores=2, memory_mib=1024, vram_mib=0)
# The node after the outcome credited the job. The other allocation still
# holds its share, so a second credit cannot hide behind the cap (ADR 0092).
ONE_CREDIT = ResourceRequirements(cpu_cores=6, memory_mib=15360, vram_mib=0)

BACKENDS = ("in_memory", "postgres")
FINISHED = {
    "completed": JobStatus.COMPLETED,
    "failed": JobStatus.FAILED,
}
CASES = [(backend, state) for backend in BACKENDS for state in FINISHED]


class _World:
    pass


def _world(backend, request, finish):
    """
    One node holding only another allocation, because the outcome already
    credited the job, and the finished job, which keeps its node.
    """
    if backend == "in_memory":
        jobs, nodes, leases = (
            InMemoryJobRepository(),
            InMemoryNodeRepository(),
            InMemoryLeaseRepository(),
        )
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
        jobs, nodes, leases = (
            PostgresJobRepository(pool),
            PostgresNodeRepository(pool),
            PostgresLeaseRepository(pool),
        )

    node = make_node(capacity=CAPACITY)
    node.allocate(OTHER)
    nodes.save(node)
    job = make_job(resources=JOB)
    job.queue()
    job.assign_to(node.id)
    job.start()
    finish(job)
    jobs.save(job)

    w = _World()
    w.jobs, w.nodes, w.leases, w.node, w.job = jobs, nodes, leases, node, job
    return w


def _finish(state):
    if state == "completed":
        return lambda job: job.complete(exit_code=0)
    return lambda job: job.fail(exit_code=1)


def _cancel_after_request(job):
    job.request_cancellation()
    job.confirm_cancelled(exit_code=-15)


def _read(w):
    job = w.jobs.get_by_id(w.job.id, T)
    assert job is not None
    return job


def _release(w):
    return release_held_capacity(
        _read(w),
        w.node.id,
        job_repository=w.jobs,
        node_repository=w.nodes,
    )


def _assert_a_reclaim_returns_nothing_and_the_job_is_kept(w, status):
    reclaimed = reclaim_job(
        _read(w),
        w.node,
        lease_repository=w.leases,
        node_repository=w.nodes,
        job_repository=w.jobs,
        lease_already_deleted=True,
    )

    assert reclaimed is False
    after = w.nodes.get_by_id(w.node.id, T)
    assert after is not None
    assert after.available == ONE_CREDIT
    stored = _read(w)
    assert stored.status == status
    assert stored.assigned_node_id == w.node.id


@pytest.mark.parametrize(
    ("backend", "state"),
    CASES,
    ids=[f"{backend}-{state}" for backend, state in CASES],
)
def test_the_capacity_token_refuses_a_finished_job(
    backend: str,
    state: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a completed or failed job is refused by the capacity token
    before any write, and a reclaim returns nothing. The node stays at one
    credit and the job keeps its status and its node.
    """
    w = _world(backend, request, _finish(state))

    with pytest.raises(InvalidJobTransition):
        _release(w)

    _assert_a_reclaim_returns_nothing_and_the_job_is_kept(w, FINISHED[state])


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_job_cancelled_after_a_request_returns_no_capacity_again(
    backend: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130 and ADR 0029: the outcome that confirmed the cancel credited
    the node, so the capacity token and a reclaim both return nothing. The
    node stays at one credit and the job keeps its status and its node.
    """
    w = _world(backend, request, _cancel_after_request)

    assert _release(w) is False

    _assert_a_reclaim_returns_nothing_and_the_job_is_kept(w, JobStatus.CANCELLED)
