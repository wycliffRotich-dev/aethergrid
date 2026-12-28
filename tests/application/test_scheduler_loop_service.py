from app.application.services.assign_worker_service import (
    AssignWorkerService,
)
from app.application.services.record_job_events_service import (
    RecordJobEventsService,
)
from app.application.services.scheduler_loop_service import (
    SchedulerLoopService,
)
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.enums.job_status import JobStatus
from app.domain.enums.worker_status import WorkerStatus
from app.domain.services.scheduler import Scheduler
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.node_id import NodeId
from app.domain.value_objects.resource_requirements import (
    ResourceRequirements,
)
from app.domain.value_objects.worker_id import WorkerId
from app.infrastructure.repositories.in_memory_event_repository import (
    InMemoryEventRepository,
)
from app.infrastructure.repositories.in_memory_job_repository import (
    InMemoryJobRepository,
)
from app.infrastructure.repositories.in_memory_node_repository import (
    InMemoryNodeRepository,
)
from app.infrastructure.repositories.in_memory_worker_repository import (
    InMemoryWorkerRepository,
)
from app.infrastructure.repositories.sqlite_connection import (
    create_connection,
)
from app.infrastructure.repositories.sqlite_node_repository import (
    SqliteNodeRepository,
)
from tests.support.jobs import make_job
from tests.support.nodes import make_node
from tests.support.workers import make_worker


def test_scheduler_loop_schedules_queued_jobs() -> None:
    """
    Queued jobs should automatically be scheduled
    onto healthy compute nodes.
    """
    node = make_node(
        id=NodeId.new(),
        capacity=ResourceRequirements(
            cpu_cores=16,
            memory_mib=32768,
            vram_mib=16384,
        ),
    )
    job = make_job(
        id=JobId.new(),
        resources=ResourceRequirements(
            cpu_cores=4,
            memory_mib=4096,
            vram_mib=2048,
        ),
    )
    job.queue()
    jobs = InMemoryJobRepository([job])
    nodes = InMemoryNodeRepository([node])
    service = SchedulerLoopService(
        jobs,
        nodes,
        Scheduler(),
    )
    service.execute()
    assert job.status == JobStatus.SCHEDULED
    assert job.assigned_node_id == node.id


def test_scheduler_loop_assigns_idle_worker_and_starts_job() -> None:
    """
    When an idle worker exists on the selected node, a
    single tick must both schedule the job onto the node
    and hand it to that worker, moving the worker to BUSY
    and attaching the job as its running_job. The job itself
    stays SCHEDULED, not RUNNING: assignment means the worker
    now holds the job, not that execution has begun. A job
    only transitions to RUNNING once whatever is actually
    executing it confirms it has started (see ADR 0019) --
    reporting RUNNING any earlier would be the system lying
    about its own state. This is the full pipeline that
    CreateJobService used to only get half of (node
    allocation, with no worker assignment); it must be
    covered here since SchedulerLoopService is now the single
    place scheduling and assignment both happen.
    """
    node = make_node(
        id=NodeId.new(),
        capacity=ResourceRequirements(
            cpu_cores=16,
            memory_mib=32768,
            vram_mib=16384,
        ),
    )

    worker = make_worker(
        id=WorkerId.new(),
        node=node,
        status=WorkerStatus.IDLE,
    )

    job = make_job(
        id=JobId.new(),
        resources=ResourceRequirements(
            cpu_cores=4,
            memory_mib=4096,
            vram_mib=2048,
        ),
    )
    job.queue()

    jobs = InMemoryJobRepository([job])
    nodes = InMemoryNodeRepository([node])
    workers = InMemoryWorkerRepository([worker])

    assign_worker_service = AssignWorkerService(
        worker_repository=workers,
    )

    service = SchedulerLoopService(
        jobs,
        nodes,
        Scheduler(),
        assign_worker_service=assign_worker_service,
    )

    service.execute()

    assert job.status == JobStatus.SCHEDULED
    assert job.assigned_node_id == node.id

    stored_worker = workers.get_by_id(worker.id, worker.tenant_id)
    assert stored_worker is not None
    assert stored_worker.status == WorkerStatus.BUSY
    assert stored_worker.running_job is job
def test_scheduler_loop_records_job_scheduled_event() -> None:
    """
    Scheduling a job onto a node must record a JobScheduled
    event, the same way CreateJobService already records
    JobCreated -- the event history should reflect the job's
    real lifecycle, not just its creation.
    """
    node = make_node(
        id=NodeId.new(),
        capacity=ResourceRequirements(
            cpu_cores=16,
            memory_mib=32768,
            vram_mib=16384,
        ),
    )

    job = make_job(
        id=JobId.new(),
        resources=ResourceRequirements(
            cpu_cores=4,
            memory_mib=4096,
            vram_mib=2048,
        ),
    )
    job.queue()

    jobs = InMemoryJobRepository([job])
    nodes = InMemoryNodeRepository([node])
    events = InMemoryEventRepository()

    record_job_events_service = RecordJobEventsService(
        event_repository=events,
    )

    service = SchedulerLoopService(
        jobs,
        nodes,
        Scheduler(),
        record_job_events_service=record_job_events_service,
    )

    service.execute()

    recorded = events.list(DEFAULT_TENANT_ID)

    assert len(recorded) == 1
    assert recorded[0].event_type == "JobScheduled"
    assert recorded[0].aggregate_id == str(job.id)
    assert recorded[0].aggregate_type == "Job"


def test_scheduler_loop_leaves_the_job_queued_when_allocation_is_refused() -> None:
    """
    ADR 0105: when the repository refuses the allocation, the scheduler
    must leave the job QUEUED, assigned to no node, and must not save or
    record anything for it. The job is retried on the next tick.
    """
    node = make_node(id=NodeId.new())
    job = make_job(id=JobId.new())
    job.queue()

    class _RefusingNodeRepository(InMemoryNodeRepository):
        def allocate(self, node_id, tenant_id, requirements):
            return False

    jobs = InMemoryJobRepository([job])
    nodes = _RefusingNodeRepository([node])
    events = InMemoryEventRepository()

    service = SchedulerLoopService(
        jobs,
        nodes,
        Scheduler(),
        record_job_events_service=RecordJobEventsService(
            event_repository=events,
        ),
    )

    service.execute()

    assert job.status == JobStatus.QUEUED
    assert job.assigned_node_id is None
    assert events.list(DEFAULT_TENANT_ID) == []


def test_scheduler_loop_uses_the_updated_snapshot_within_a_tick() -> None:
    """
    ADR 0105: after one job fills a node, later jobs in the same tick
    must be matched against the node's remaining capacity, not the
    snapshot loaded before the allocation. Two nodes with room for one
    job each must both be used in one tick. Runs on SQLite because the
    in-memory repository mutates the same object the scheduler holds and
    so would hide a stale snapshot.
    """
    node_a = make_node(
        id=NodeId.new(),
        capacity=ResourceRequirements(
            cpu_cores=1,
            memory_mib=1024,
            vram_mib=0,
        ),
    )
    node_b = make_node(
        id=NodeId.new(),
        capacity=ResourceRequirements(
            cpu_cores=1,
            memory_mib=1024,
            vram_mib=0,
        ),
    )

    job_a = make_job(id=JobId.new())
    job_a.queue()
    job_b = make_job(id=JobId.new())
    job_b.queue()

    jobs = InMemoryJobRepository([job_a, job_b])
    connection = create_connection(":memory:")
    nodes = SqliteNodeRepository(connection)
    nodes.save(node_a)
    nodes.save(node_b)

    service = SchedulerLoopService(jobs, nodes, Scheduler())
    service.execute()

    assert job_a.status == JobStatus.SCHEDULED
    assert job_b.status == JobStatus.SCHEDULED
    assert job_a.assigned_node_id is not None
    assert job_b.assigned_node_id is not None
    assert job_a.assigned_node_id != job_b.assigned_node_id

    connection.close()


def test_scheduler_loop_tries_another_node_when_allocation_is_refused() -> None:
    """
    ADR 0105 and ADR 0127: when the repository refuses the allocation on
    the chosen node, the scheduler drops that node for the rest of the
    tick and places the job on another node that has room.
    """
    refused = make_node(
        id=NodeId.new(),
        capacity=ResourceRequirements(cpu_cores=1, memory_mib=1024, vram_mib=0),
    )
    roomy = make_node(
        id=NodeId.new(),
        capacity=ResourceRequirements(cpu_cores=4, memory_mib=8192, vram_mib=0),
    )
    attempts: list[NodeId] = []

    class _RefusesOneNode(InMemoryNodeRepository):
        def allocate(self, node_id, tenant_id, requirements):
            attempts.append(node_id)
            if node_id == refused.id:
                return False
            return super().allocate(node_id, tenant_id, requirements)

    job = make_job(id=JobId.new())
    job.queue()

    SchedulerLoopService(
        InMemoryJobRepository([job]),
        _RefusesOneNode([refused, roomy]),
        Scheduler(),
    ).execute()

    assert attempts == [refused.id, roomy.id]
    assert job.status == JobStatus.SCHEDULED
    assert job.assigned_node_id == roomy.id
