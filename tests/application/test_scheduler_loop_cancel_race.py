from __future__ import annotations

import pytest

from app.application.services.assign_worker_service import (
    AssignWorkerService,
)
from app.application.services.cancel_job_service import (
    CancelJobService,
)
from app.application.services.record_job_events_service import (
    RecordJobEventsService,
)
from app.application.services.scheduler_loop_service import (
    SchedulerLoopService,
)
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.enums.job_status import JobStatus
from app.domain.exceptions.no_available_node_error import (
    NoAvailableNodeError,
)
from app.domain.services.scheduler import Scheduler
from app.infrastructure.repositories.in_memory_event_repository import (
    InMemoryEventRepository,
)
from app.infrastructure.repositories.in_memory_job_repository import (
    InMemoryJobRepository,
)
from app.infrastructure.repositories.in_memory_node_repository import (
    InMemoryNodeRepository,
)
from app.infrastructure.repositories.sqlite_connection import (
    create_connection,
)
from app.infrastructure.repositories.sqlite_job_repository import (
    SqliteJobRepository,
)
from app.infrastructure.repositories.sqlite_node_repository import (
    SqliteNodeRepository,
)
from tests.support.jobs import make_job
from tests.support.nodes import make_node

# SQLite rebuilds a job on every read, as Postgres does, so the scheduler
# holds its own copy. The in-memory repository hands back the stored
# object, so a cancel changes the very job the scheduler holds. The race
# has to be safe on both (ADR 0130).
BACKENDS = ("in_memory", "sqlite")


def _repositories(backend):
    """
    A job and a node repository on one backend, each with a hook that runs
    once: on_allocate just before the node repository allocates, and
    on_scheduled just after the job repository first stores a SCHEDULED
    job. Both points lie between what the scheduler read and what it does
    next, on main and with the fence alike.
    """
    if backend == "in_memory":
        job_base, node_base, args = (
            InMemoryJobRepository,
            InMemoryNodeRepository,
            (),
        )
    else:
        connection = create_connection(":memory:")
        job_base, node_base, args = (
            SqliteJobRepository,
            SqliteNodeRepository,
            (connection,),
        )

    class Jobs(job_base):
        on_scheduled = None

        def _after_write(self, job):
            if job.status == JobStatus.SCHEDULED and self.on_scheduled is not None:
                hook, self.on_scheduled = self.on_scheduled, None
                hook()

        def save(self, job):
            super().save(job)
            self._after_write(job)

        def save_if_unchanged(self, job, expected):
            wrote = super().save_if_unchanged(job, expected)
            if wrote:
                self._after_write(job)
            return wrote

    class Nodes(node_base):
        on_allocate = None

        def allocate(self, node_id, tenant_id, requirements):
            if self.on_allocate is not None:
                hook, self.on_allocate = self.on_allocate, None
                hook()
            return super().allocate(node_id, tenant_id, requirements)

    return Jobs(*args), Nodes(*args)


class _NoIdleWorker(AssignWorkerService):
    """
    Records each job it is asked to assign, runs an optional hook, and
    then reports that no idle worker is available, as the real service
    does when the node's worker is busy or still starting.
    """

    def __init__(self, before=None) -> None:
        self.calls: list = []
        self._before = before

    def execute(self, job):
        self.calls.append(job.id)
        if self._before is not None:
            self._before()
        raise NoAvailableNodeError(
            "No idle worker is available on the assigned node."
        )


def _setup(backend):
    jobs, nodes = _repositories(backend)
    node = make_node()
    nodes.save(node)
    job = make_job()
    job.queue()
    jobs.save(job)
    events = InMemoryEventRepository()
    record = RecordJobEventsService(event_repository=events)
    cancel = CancelJobService(jobs)
    return jobs, nodes, node, job, events, record, cancel


def _event_types(events) -> list:
    return [event.event_type for event in events.list(DEFAULT_TENANT_ID)]


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_job_cancelled_before_the_scheduler_writes_it_stays_cancelled(
    backend: str,
) -> None:
    """
    ADR 0130: the scheduler reads the queue once per tick. A job cancelled
    after that read and before the scheduler writes it must stay
    CANCELLED, with no node, no JobScheduled event, and the node's
    capacity as it was.
    """
    jobs, nodes, node, job, events, record, cancel = _setup(backend)
    nodes.on_allocate = lambda: cancel.execute(job.id, DEFAULT_TENANT_ID)

    SchedulerLoopService(
        jobs,
        nodes,
        Scheduler(),
        record_job_events_service=record,
    ).execute()

    assert nodes.on_allocate is None, "the race point was never reached"
    stored = jobs.get_by_id(job.id, DEFAULT_TENANT_ID)
    assert stored is not None
    assert stored.status == JobStatus.CANCELLED
    assert stored.assigned_node_id is None
    assert _event_types(events) == []
    after = nodes.get_by_id(node.id, DEFAULT_TENANT_ID)
    assert after is not None
    assert after.available == node.capacity


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_job_cancelled_before_the_scheduler_unschedules_it_stays_cancelled(
    backend: str,
) -> None:
    """
    ADR 0130: when no idle worker takes a scheduled job, the scheduler puts
    it back in the queue. A job cancelled in between must stay CANCELLED,
    with no JobUnscheduled event, and the node's capacity returned once.
    """
    jobs, nodes, node, job, events, record, cancel = _setup(backend)
    assign = _NoIdleWorker(
        before=lambda: cancel.execute(job.id, DEFAULT_TENANT_ID),
    )

    SchedulerLoopService(
        jobs,
        nodes,
        Scheduler(),
        assign_worker_service=assign,
        record_job_events_service=record,
    ).execute()

    assert assign.calls == [job.id], "the race point was never reached"
    stored = jobs.get_by_id(job.id, DEFAULT_TENANT_ID)
    assert stored is not None
    assert stored.status == JobStatus.CANCELLED
    # The capacity token (ADR 0130 slice 2a): the job no longer holds
    # the node, so no later path can return its capacity again.
    assert stored.assigned_node_id is None
    assert _event_types(events) == ["JobScheduled"]
    after = nodes.get_by_id(node.id, DEFAULT_TENANT_ID)
    assert after is not None
    assert after.available == node.capacity


@pytest.mark.parametrize("backend", BACKENDS)
def test_a_job_cancelled_right_after_it_is_scheduled_gets_no_worker(
    backend: str,
) -> None:
    """
    ADR 0130: a cancel that lands just after the scheduler stored SCHEDULED
    must stop the tick from handing the job to a worker. The job stays
    CANCELLED and the node's capacity is returned.
    """
    jobs, nodes, node, job, events, record, cancel = _setup(backend)
    jobs.on_scheduled = lambda: cancel.execute(job.id, DEFAULT_TENANT_ID)
    assign = _NoIdleWorker()

    SchedulerLoopService(
        jobs,
        nodes,
        Scheduler(),
        assign_worker_service=assign,
        record_job_events_service=record,
    ).execute()

    assert jobs.on_scheduled is None, "the race point was never reached"
    assert assign.calls == []
    stored = jobs.get_by_id(job.id, DEFAULT_TENANT_ID)
    assert stored is not None
    assert stored.status == JobStatus.CANCELLED
    # The capacity token (ADR 0130 slice 2a): the job no longer holds
    # the node, so no later path can return its capacity again.
    assert stored.assigned_node_id is None
    assert _event_types(events) == ["JobScheduled"]
    after = nodes.get_by_id(node.id, DEFAULT_TENANT_ID)
    assert after is not None
    assert after.available == node.capacity
