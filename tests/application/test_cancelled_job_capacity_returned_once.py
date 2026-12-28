"""
ADR 0130 slice 2a: a cancelled job's node capacity is returned exactly once,
by the writer whose fenced write clears the job's node.
"""

from __future__ import annotations

import copy

import pytest
from psycopg_pool import ConnectionPool

from app.application.services.job_execution_support import reclaim_job
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.enums.job_status import JobStatus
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

CAPACITY = ResourceRequirements(cpu_cores=8, memory_mib=16384, vram_mib=0)
JOB = ResourceRequirements(cpu_cores=1, memory_mib=512, vram_mib=0)
OTHER = ResourceRequirements(cpu_cores=2, memory_mib=1024, vram_mib=0)
# The node after one credit for the cancelled job: the other allocation
# still holds its share.
ONE_CREDIT = ResourceRequirements(cpu_cores=6, memory_mib=15360, vram_mib=0)

CASES = [
    ("in_memory", "read_again"),
    ("in_memory", "deep_copy"),
    ("postgres", "read_again"),
    ("postgres", "deep_copy"),
]


def _repositories(backend, request):
    if backend == "in_memory":
        return (
            InMemoryJobRepository(),
            InMemoryNodeRepository(),
            InMemoryLeaseRepository(),
        )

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
    return (
        PostgresJobRepository(pool),
        PostgresNodeRepository(pool),
        PostgresLeaseRepository(pool),
    )


@pytest.mark.parametrize(
    ("backend", "second_read"),
    CASES,
    ids=[f"{backend}-{read}" for backend, read in CASES],
)
def test_two_releases_of_one_cancelled_job_credit_its_node_once(
    backend: str,
    second_read: str,
    request: pytest.FixtureRequest,
) -> None:
    """
    ADR 0130: a job's node capacity is returned by the writer whose fenced
    write clears the job's node, and by no one else. Two recovery calls
    that both read the cancelled job before either releases must credit
    the node once. The node also holds another allocation, so the cap at
    full capacity cannot hide a second credit (ADR 0092).

    read_again is a second read as the backend returns it: the in-memory
    repository hands back the same stored object, Postgres a new copy.
    deep_copy is a copy taken before either release, as a reader on
    another connection holds it.
    """
    jobs, nodes, leases = _repositories(backend, request)
    node = make_node(capacity=CAPACITY)
    node.allocate(JOB)
    node.allocate(OTHER)
    nodes.save(node)
    job = make_job(resources=JOB)
    job.queue()
    job.assign_to(node.id)
    job.cancel()
    jobs.save(job)

    first = jobs.get_by_id(job.id, DEFAULT_TENANT_ID)
    second = jobs.get_by_id(job.id, DEFAULT_TENANT_ID)
    if second_read == "deep_copy":
        second = copy.deepcopy(second)

    for read in (first, second):
        assert read is not None
        reclaim_job(
            read,
            node,
            lease_repository=leases,
            node_repository=nodes,
            job_repository=jobs,
            lease_already_deleted=True,
        )

    after = nodes.get_by_id(node.id, DEFAULT_TENANT_ID)
    assert after is not None
    assert after.available == ONE_CREDIT
    stored = jobs.get_by_id(job.id, DEFAULT_TENANT_ID)
    assert stored is not None
    assert stored.status == JobStatus.CANCELLED
    assert stored.assigned_node_id is None
