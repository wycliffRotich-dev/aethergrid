"""
ADR 0132: a worker's running job is rebuilt from the jobs row with its
stored version, so a fenced start from that job is not refused.
"""

from __future__ import annotations

import pytest
from psycopg_pool import ConnectionPool

from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.infrastructure.repositories.postgres_job_repository import (
    PostgresJobRepository,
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


@pytest.fixture
def pool(test_database_url):
    test_pool = ConnectionPool(
        test_database_url,
        min_size=1,
        max_size=5,
        open=True,
        kwargs={"autocommit": True},
    )
    with test_pool.connection() as conn:
        conn.execute("TRUNCATE leases, workers, jobs, nodes CASCADE")
    yield test_pool
    test_pool.close()


def test_a_workers_job_is_rebuilt_with_its_stored_version(pool) -> None:
    nodes = PostgresNodeRepository(pool)
    jobs = PostgresJobRepository(pool)
    workers = PostgresWorkerRepository(pool)
    node = make_node()
    nodes.save(node)
    job = make_job()
    job.queue()
    job.assign_to(node.id)
    jobs.save(job)
    jobs.save(job)
    assert job.version == 1
    worker = make_worker(node=node)
    worker.ready()
    worker.accept(job)
    workers.save(worker)

    fetched = workers.get_by_id(worker.id, DEFAULT_TENANT_ID)

    assert fetched is not None
    assert fetched.running_job is not None
    assert fetched.running_job.version == 1
