from __future__ import annotations

import sys
import threading
import traceback
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest

from app.domain.entities.event import Event
from app.domain.entities.job import Job
from app.domain.entities.node import Node
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.value_objects.event_id import EventId
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.node_id import NodeId
from app.domain.value_objects.resource_requirements import (
    ResourceRequirements,
)
from app.infrastructure.repositories.sqlite_connection import (
    create_connection,
)
from app.infrastructure.repositories.sqlite_event_repository import (
    SqliteEventRepository,
)
from app.infrastructure.repositories.sqlite_job_repository import (
    SqliteJobRepository,
)
from app.infrastructure.repositories.sqlite_node_repository import (
    SqliteNodeRepository,
)
from tests.support.jobs import make_job
from tests.support.nodes import make_node

THREADS = 8
ROUNDS = 120


@pytest.fixture()
def fast_thread_switching() -> Iterator[None]:
    """
    Make the interpreter offer the GIL to another thread far
    more often, so a missing lock shows up in a short run.
    """
    previous = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        yield
    finally:
        sys.setswitchinterval(previous)


def _make_job() -> Job:
    return make_job(
        id=JobId.new(),
        resources=ResourceRequirements(
            cpu_cores=2,
            memory_mib=2048,
        ),
        priority=0,
        constraints={},
        max_retries=3,
    )


def _make_node() -> Node:
    return make_node(
        id=NodeId.new(),
        capacity=ResourceRequirements(
            cpu_cores=4,
            memory_mib=4096,
            vram_mib=0,
        ),
        labels={"zone": "us-east"},
        last_seen_at=datetime.now(UTC),
        draining=False,
    )


def _describe(error: Exception) -> str:
    """
    Name the error, its message and the innermost function it
    was raised in, so a red run shows where each failure began.
    """
    frame = traceback.extract_tb(error.__traceback__)[-1]
    return f"{type(error).__name__}: {error} (in {frame.name})"


def test_three_repositories_on_one_connection_survive_concurrent_threads(
    fast_thread_switching: None,
) -> None:
    """
    The sqlite backend builds the job, node and event repositories
    over one connection (see _build_repositories), and since ADR
    0032 the cluster tick runs on a worker thread while requests
    run on the event loop and its thread pool. Many threads using
    the shared connection at once must neither raise nor lose or
    duplicate a row.
    """
    connection = create_connection(":memory:")
    jobs = SqliteJobRepository(connection)
    nodes = SqliteNodeRepository(connection)
    events = SqliteEventRepository(connection)
    barrier = threading.Barrier(THREADS)

    def worker(thread_index: int) -> list[str]:
        failures: list[str] = []
        barrier.wait()
        for round_index in range(ROUNDS):
            job = _make_job()
            node = _make_node()
            aggregate = f"job-{thread_index}-{round_index}"
            event = Event(
                id=EventId.new(),
                aggregate_id=aggregate,
                aggregate_type="Job",
                tenant_id=DEFAULT_TENANT_ID,
                event_type="JobCreated",
            )
            try:
                jobs.save(job)
                loaded_job = jobs.get_by_id(job.id, job.tenant_id)
                if loaded_job is None:
                    failures.append("a saved job was not found")
                elif loaded_job.id != job.id:
                    failures.append("a job read back was a different job")
                nodes.save(node)
                loaded_node = nodes.get_by_id(node.id, node.tenant_id)
                if loaded_node is None:
                    failures.append("a saved node was not found")
                elif loaded_node.id != node.id:
                    failures.append("a node read back was a different node")
                events.save(event)
                found = events.list_by_aggregate(aggregate, DEFAULT_TENANT_ID)
                if len(found) != 1:
                    failures.append("an event was lost or duplicated")
                elif found[0].id != event.id:
                    failures.append("an event read back was a different event")
            except Exception as error:
                failures.append(_describe(error))
        return failures

    with ThreadPoolExecutor(max_workers=THREADS) as pool:
        results = list(pool.map(worker, range(THREADS)))

    failures = sorted({failure for result in results for failure in result})
    assert not failures, "\n".join(failures)

    expected = THREADS * ROUNDS
    assert len(jobs.list_across_tenants()) == expected
    assert len(nodes.list_across_tenants()) == expected
    assert len(events.list(DEFAULT_TENANT_ID)) == expected
