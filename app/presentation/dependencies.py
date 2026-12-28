from __future__ import annotations

import os

from psycopg_pool import ConnectionPool

from app.application.reconciliation.reconciliation_loop import (
    ReconciliationLoop,
)
from app.application.reconciliation.recover_expired_lease_service import (
    RecoverExpiredLeaseService,
)
from app.application.reconciliation.recover_offline_node_service import (
    RecoverOfflineNodeService,
)
from app.application.reconciliation.recover_orphaned_job_service import (
    RecoverOrphanedJobService,
)
from app.application.scheduler_leadership import (
    SchedulerLeadership,
)
from app.application.services.acquire_lease_service import (
    AcquireLeaseService,
)
from app.application.services.assign_worker_service import (
    AssignWorkerService,
)
from app.application.services.authenticate_api_key_service import (
    AuthenticateApiKeyService,
)
from app.application.services.cancel_job_service import (
    CancelJobService,
)
from app.application.services.cluster_capacity_service import (
    ClusterCapacityService,
)
from app.application.services.cluster_health_service import (
    ClusterHealthService,
)
from app.application.services.cluster_tick_service import (
    ClusterTickService,
)
from app.application.services.cluster_utilization_service import (
    ClusterUtilizationService,
)
from app.application.services.create_api_key_service import (
    CreateApiKeyService,
)
from app.application.services.create_job_service import (
    CreateJobService,
)
from app.application.services.create_node_service import (
    CreateNodeService,
)
from app.application.services.create_worker_service import (
    CreateWorkerService,
)
from app.application.services.drain_node_service import (
    DrainNodeService,
)
from app.application.services.error_tracking_service import (
    ErrorTrackingService,
)
from app.application.services.get_job_history_service import (
    GetJobHistoryService,
)
from app.application.services.get_job_service import (
    GetJobService,
)
from app.application.services.get_lease_for_worker_service import (
    GetLeaseForWorkerService,
)
from app.application.services.get_node_service import (
    GetNodeService,
)
from app.application.services.get_worker_service import (
    GetWorkerService,
)
from app.application.services.heartbeat_node_service import (
    HeartbeatNodeService,
)
from app.application.services.job_execution_service import (
    JobExecutionService,
)
from app.application.services.list_events_service import (
    ListEventsService,
)
from app.application.services.list_issued_api_keys_service import (
    ListIssuedApiKeysService,
)
from app.application.services.list_jobs_service import (
    ListJobsService,
)
from app.application.services.list_nodes_service import (
    ListNodesService,
)
from app.application.services.list_offline_nodes_service import (
    ListOfflineNodesService,
)
from app.application.services.list_queued_jobs_service import (
    ListQueuedJobsService,
)
from app.application.services.list_workers_service import (
    ListWorkersService,
)
from app.application.services.mark_dead_workers_service import (
    MarkDeadWorkersService,
)
from app.application.services.rate_limiter_service import (
    RateLimiterService,
)
from app.application.services.record_job_events_service import (
    RecordJobEventsService,
)
from app.application.services.record_lease_reclaim_service import (
    RecordLeaseReclaimService,
)
from app.application.services.record_lease_refusal_service import (
    RecordLeaseRefusalService,
)
from app.application.services.record_scenario_run_service import (
    RecordScenarioRunService,
)
from app.application.services.register_worker_service import (
    RegisterWorkerService,
)
from app.application.services.release_lease_service import (
    ReleaseLeaseService,
)
from app.application.services.remove_offline_node_service import (
    RemoveOfflineNodeService,
)
from app.application.services.renew_lease_service import (
    RenewLeaseService,
)
from app.application.services.report_job_outcome_service import (
    ReportJobOutcomeService,
)
from app.application.services.request_logging_service import (
    RequestLoggingService,
)
from app.application.services.resolve_tenant_service import (
    ResolveTenantService,
)
from app.application.services.retry_job_service import (
    RetryJobService,
)
from app.application.services.revoke_api_key_service import (
    RevokeApiKeyService,
)
from app.application.services.scheduler_loop_service import (
    SchedulerLoopService,
)
from app.application.services.start_job_service import (
    StartJobService,
)
from app.application.services.worker_heartbeat_service import (
    WorkerHeartbeatService,
)
from app.application.workers.worker_execution_loop import (
    WorkerExecutionLoop,
)
from app.domain.repositories.api_key_repository import (
    ApiKeyRepository,
)
from app.domain.repositories.event_repository import (
    EventRepository,
)
from app.domain.repositories.job_repository import (
    JobRepository,
)
from app.domain.repositories.lease_reclaim_repository import (
    LeaseReclaimRepository,
)
from app.domain.repositories.lease_refusal_repository import (
    LeaseRefusalRepository,
)
from app.domain.repositories.lease_repository import (
    LeaseRepository,
)
from app.domain.repositories.node_repository import (
    NodeRepository,
)
from app.domain.repositories.scenario_run_repository import (
    ScenarioRunRepository,
)
from app.domain.repositories.tenant_repository import (
    TenantRepository,
)
from app.domain.repositories.worker_repository import (
    WorkerRepository,
)
from app.domain.services.scheduler import Scheduler
from app.infrastructure.database_credentials import (
    resolve_database_password,
)
from app.infrastructure.in_memory_scheduler_leadership import (
    InMemorySchedulerLeadership,
)
from app.infrastructure.migrations.runner import (
    MIGRATIONS_DIR,
    load_migrations,
)
from app.infrastructure.migrations.startup_check import check_schema
from app.infrastructure.postgres_scheduler_leadership import (
    PostgresSchedulerLeadership,
)
from app.infrastructure.repositories.in_memory_api_key_repository import (
    InMemoryApiKeyRepository,
)
from app.infrastructure.repositories.in_memory_event_repository import (
    InMemoryEventRepository,
)
from app.infrastructure.repositories.in_memory_job_repository import (
    InMemoryJobRepository,
)
from app.infrastructure.repositories.in_memory_lease_reclaim_repository import (
    InMemoryLeaseReclaimRepository,
)
from app.infrastructure.repositories.in_memory_lease_refusal_repository import (
    InMemoryLeaseRefusalRepository,
)
from app.infrastructure.repositories.in_memory_lease_repository import (
    InMemoryLeaseRepository,
)
from app.infrastructure.repositories.in_memory_node_repository import (
    InMemoryNodeRepository,
)
from app.infrastructure.repositories.in_memory_scenario_run_repository import (
    InMemoryScenarioRunRepository,
)
from app.infrastructure.repositories.in_memory_tenant_repository import (
    InMemoryTenantRepository,
)
from app.infrastructure.repositories.in_memory_worker_repository import (
    InMemoryWorkerRepository,
)
from app.infrastructure.repositories.postgres_api_key_repository import (
    PostgresApiKeyRepository,
)
from app.infrastructure.repositories.postgres_event_repository import (
    PostgresEventRepository,
)
from app.infrastructure.repositories.postgres_job_repository import (
    PostgresJobRepository,
)
from app.infrastructure.repositories.postgres_lease_reclaim_repository import (
    PostgresLeaseReclaimRepository,
)
from app.infrastructure.repositories.postgres_lease_refusal_repository import (
    PostgresLeaseRefusalRepository,
)
from app.infrastructure.repositories.postgres_lease_repository import (
    PostgresLeaseRepository,
)
from app.infrastructure.repositories.postgres_node_repository import (
    PostgresNodeRepository,
)
from app.infrastructure.repositories.postgres_scenario_run_repository import (
    PostgresScenarioRunRepository,
)
from app.infrastructure.repositories.postgres_tenant_repository import (
    PostgresTenantRepository,
)
from app.infrastructure.repositories.postgres_worker_repository import (
    PostgresWorkerRepository,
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


def _build_repositories() -> tuple[
    JobRepository,
    NodeRepository,
    WorkerRepository,
    EventRepository,
    LeaseRepository,
    ApiKeyRepository,
    ConnectionPool | None,
]:
    """
    Choose the repository backend.

    postgres is the only backend with a real Lease
    repository (see ADR 0010) and is the only backend under
    which a standalone worker agent process can share state
    with this API process at all -- sqlite and memory both
    keep Worker and Lease state in this process's own memory,
    invisible to anything running outside it.

    ApiKeyRepository has no SQLite implementation at all, by
    design (see ApiKeyRepository's own docstring). The
    sqlite backend below falls back to InMemoryApiKeyRepository,
    the same way it already falls back to InMemoryWorkerRepository
    and InMemoryLeaseRepository for entities without a SQLite
    implementation.
    """

    backend = os.getenv("NEUROMESH_STORAGE_BACKEND")
    if backend is None:
        raise RuntimeError(
            "NEUROMESH_STORAGE_BACKEND is not set. Set it "
            "explicitly to 'postgres', 'sqlite', or 'memory' "
            "so the storage backend is a deliberate choice, "
            "not a silent default. A script that issues real "
            "credentials should never succeed against a "
            "throwaway in-memory store without saying so."
        )
    backend = backend.lower()
    if backend not in ("postgres", "sqlite", "memory"):
        raise RuntimeError(
            f"Unrecognized NEUROMESH_STORAGE_BACKEND: "
            f"'{backend}'. Expected one of "
            f"'postgres', 'sqlite', or 'memory'."
        )

    if backend == "postgres":
        database_url = os.environ[
            "NEUROMESH_DATABASE_URL"
        ]
        connect_kwargs: dict[str, object] = {"autocommit": True}
        password = resolve_database_password(database_url, os.environ)
        if password is not None:
            connect_kwargs["password"] = password

        pool = ConnectionPool(
            database_url,
            min_size=1,
            max_size=10,
            open=True,
            # ConnectionPool's own default timeout is 30 seconds,
            # inherited silently when left unset. That's correct
            # for nothing this pool serves: it is too slow for the
            # readiness check (see ADR 0046, which uses its own
            # 2 second override), and it is what let a single
            # reconciliation pass hold a worker thread for 30
            # seconds during a real outage (see ADR 0050, ADR
            # 0051). 5 seconds gives real traffic more headroom
            # than /health's 2 seconds while still failing fast
            # enough that no caller waits anywhere near 30s.
            timeout=5.0,
            kwargs=connect_kwargs,
        )

        return (
            PostgresJobRepository(pool),
            PostgresNodeRepository(pool),
            PostgresWorkerRepository(pool),
            PostgresEventRepository(pool),
            PostgresLeaseRepository(pool),
            PostgresApiKeyRepository(pool),
            pool,
        )

    if backend == "sqlite":
        db_path = os.getenv(
            "NEUROMESH_DB_PATH",
            "neuromesh.db",
        )

        connection = create_connection(
            db_path,
        )

        return (
            SqliteJobRepository(
                connection,
            ),
            SqliteNodeRepository(
                connection,
            ),
            InMemoryWorkerRepository(),
            SqliteEventRepository(
                connection,
            ),
            InMemoryLeaseRepository(),
            InMemoryApiKeyRepository(),
            None,
        )

    return (
        InMemoryJobRepository(),
        InMemoryNodeRepository(),
        InMemoryWorkerRepository(),
        InMemoryEventRepository(),
        InMemoryLeaseRepository(),
        InMemoryApiKeyRepository(),
        None,
    )


(
    _job_repository,
    _node_repository,
    _worker_repository,
    _event_repository,
    _lease_repository,
    _api_key_repository,
    _connection_pool,
) = _build_repositories()

# The sqlite and memory backends keep keys in memory, so they keep
# tenants in memory too, seeded with the default tenant.
_tenant_repository: TenantRepository = (
    PostgresTenantRepository(_connection_pool)
    if _connection_pool is not None
    else InMemoryTenantRepository()
)


def _build_scheduler_leadership(
    connection_pool: ConnectionPool | None,
) -> SchedulerLeadership:
    """
    Choose how this process decides whether it runs the cluster
    tick (ADR 0078).

    Postgres is the only backend a second process can share, so
    it is the only one that needs an election. The sqlite and
    memory backends keep their state in this process, so it
    always leads.
    """
    if connection_pool is None:
        return InMemorySchedulerLeadership()

    database_url = os.environ["NEUROMESH_DATABASE_URL"]
    return PostgresSchedulerLeadership(
        database_url,
        password=resolve_database_password(database_url, os.environ),
    )


_scheduler_leadership = _build_scheduler_leadership(_connection_pool)


_record_job_events_service = RecordJobEventsService(
    event_repository=_event_repository,
)


_lease_reclaim_repository: LeaseReclaimRepository = (
    PostgresLeaseReclaimRepository(_connection_pool)
    if _connection_pool is not None
    else InMemoryLeaseReclaimRepository()
)


_record_lease_reclaim_service = RecordLeaseReclaimService(
    lease_reclaim_repository=_lease_reclaim_repository,
)


_lease_refusal_repository: LeaseRefusalRepository = (
    PostgresLeaseRefusalRepository(_connection_pool)
    if _connection_pool is not None
    else InMemoryLeaseRefusalRepository()
)


_record_lease_refusal_service = RecordLeaseRefusalService(
    lease_reclaim_repository=_lease_reclaim_repository,
    lease_refusal_repository=_lease_refusal_repository,
)


_scenario_run_repository: ScenarioRunRepository = (
    PostgresScenarioRunRepository(_connection_pool)
    if _connection_pool is not None
    else InMemoryScenarioRunRepository()
)


_acquire_lease_service = AcquireLeaseService(
    lease_repository=_lease_repository,
    record_job_events_service=_record_job_events_service,
)

_renew_lease_service = RenewLeaseService(
    lease_repository=_lease_repository,
    record_lease_refusal_service=_record_lease_refusal_service,
)


_release_lease_service = ReleaseLeaseService(
    lease_repository=_lease_repository,
    worker_repository=_worker_repository,
    record_job_events_service=_record_job_events_service,
    job_repository=_job_repository,
    record_lease_refusal_service=_record_lease_refusal_service,
)


_report_job_outcome_service = ReportJobOutcomeService(
    worker_repository=_worker_repository,
    job_repository=_job_repository,
    node_repository=_node_repository,
    lease_repository=_lease_repository,
    release_lease_service=_release_lease_service,
    record_job_events_service=_record_job_events_service,
)


_assign_worker_service = AssignWorkerService(
    worker_repository=_worker_repository,
    acquire_lease_service=_acquire_lease_service,
    record_job_events_service=_record_job_events_service,
)

_register_worker_service = RegisterWorkerService(
    worker_repository=_worker_repository,
)


_job_execution_service = JobExecutionService()


_worker_execution_loop = WorkerExecutionLoop(
    worker_repository=_worker_repository,
    job_repository=_job_repository,
    node_repository=_node_repository,
    lease_repository=_lease_repository,
    renew_lease_service=_renew_lease_service,
    release_lease_service=_release_lease_service,
    job_execution_service=_job_execution_service,
    record_job_events_service=_record_job_events_service,
)

_domain_scheduler = Scheduler()


_scheduler_loop_service = SchedulerLoopService(
    job_repository=_job_repository,
    node_repository=_node_repository,
    scheduler=_domain_scheduler,
    assign_worker_service=_assign_worker_service,
    record_job_events_service=_record_job_events_service,
)

_cluster_tick_service = ClusterTickService(
    scheduler_loop_service=_scheduler_loop_service,
    worker_execution_loop=_worker_execution_loop,
    worker_repository=_worker_repository,
)
_mark_dead_workers_service = MarkDeadWorkersService(
    worker_repository=_worker_repository,
)
_recover_expired_lease_service = RecoverExpiredLeaseService(
    worker_repository=_worker_repository,
    job_repository=_job_repository,
    lease_repository=_lease_repository,
    node_repository=_node_repository,
    record_job_events_service=_record_job_events_service,
    record_lease_reclaim_service=_record_lease_reclaim_service,
)
_recover_offline_node_service = RecoverOfflineNodeService(
    node_repository=_node_repository,
    worker_repository=_worker_repository,
    job_repository=_job_repository,
    lease_repository=_lease_repository,
    record_job_events_service=_record_job_events_service,
    record_lease_reclaim_service=_record_lease_reclaim_service,
)
_recover_orphaned_job_service = RecoverOrphanedJobService(
    job_repository=_job_repository,
    worker_repository=_worker_repository,
    lease_repository=_lease_repository,
    node_repository=_node_repository,
    record_job_events_service=_record_job_events_service,
)
_reconciliation_loop = ReconciliationLoop(
    mark_dead_workers_service=_mark_dead_workers_service,
    recover_expired_lease_service=_recover_expired_lease_service,
    recover_offline_node_service=_recover_offline_node_service,
    recover_orphaned_job_service=_recover_orphaned_job_service,
)


# capacity is the burst allowance: enough tokens for a caller to act
# freely after being idle. refill_rate_per_second must exceed the
# dashboard's own sustained polling draw, or the bucket drains
# indefinitely no matter how large capacity is, regardless of who
# else is calling the API. The dashboard alone polls 4 endpoints
# (jobs, events, nodes, workers) every 3 seconds, ~1.33 requests/sec
# per open tab; 10/sec leaves headroom for several tabs plus manual
# actions on top.
_rate_limiter_service = RateLimiterService(
    capacity=60,
    refill_rate_per_second=10.0,
)


_request_logging_service = RequestLoggingService()


_error_tracking_service = ErrorTrackingService()


def get_reconciliation_loop() -> ReconciliationLoop:
    """
    Return the ReconciliationLoop, the single entry point for
    detecting and repairing state left inconsistent by dead
    workers, expired leases, and offline nodes.
    """
    return _reconciliation_loop

def get_node_repository() -> NodeRepository:
    """
    Return the NodeRepository, the single shared instance
    used to check real storage-backend connectivity for the
    health endpoint (a cheap, read-only list() call proves
    the configured backend -- postgres, sqlite, or memory --
    is actually reachable, not just that the process is up).
    """
    return _node_repository

def get_connection_pool() -> ConnectionPool | None:
    """
    Return the shared postgres ConnectionPool, or None under
    sqlite/memory (see ADR 0046). Deliberately not routed
    through NodeRepository: the health endpoint needs to fail
    fast on its own short timeout, not inherit the pool's
    general-purpose default (30s, see ADR 0046's Context),
    which every other caller correctly relies on.
    """
    return _connection_pool


def check_database_reachable(timeout_seconds: float) -> None:
    """
    Prove that the database behind the shared pool is reachable, and
    raise what the pool or the query raises when it is not.

    Waits at most timeout_seconds for a connection. The caller's
    timeout is used and not the pool's general purpose default of 30
    seconds, so a health check can fail fast (ADR 0046). Does nothing
    when there is no pool, which is sqlite and memory: there is no
    network round trip to hang on there.
    """
    if _connection_pool is None:
        return
    with _connection_pool.connection(timeout=timeout_seconds) as conn:
        conn.execute("SELECT 1")


def get_scheduler_leadership() -> SchedulerLeadership:
    """
    Return the SchedulerLeadership that decides whether this
    process runs the cluster tick (ADR 0078).
    """
    return _scheduler_leadership


def check_database_schema(
    pool: ConnectionPool | None,
) -> tuple[int, ...]:
    """
    Check that the database behind pool matches the migrations this
    build ships, and return the recorded versions that are ahead of it
    (ADR 0072).

    Takes the pool from the caller, so the lifespan checks the same pool
    it waited on. Does nothing when pool is None, which is sqlite and
    memory: the repositories there upgrade their own files. The
    migration set is loaded here and not at import, so a broken
    migrations directory fails the startup with one clear message and
    does not break every module that imports this one.
    """
    if pool is None:
        return ()
    return check_schema(pool, load_migrations(MIGRATIONS_DIR))

def get_rate_limiter_service() -> RateLimiterService:
    """
    Return the RateLimiterService, a single shared instance
    so every request across every router draws from the same
    per-ApiKey buckets (see ADR 0021).
    """
    return _rate_limiter_service

def get_request_logging_service() -> RequestLoggingService:
    """
    Return the RequestLoggingService, a single shared instance
    so every request logged across the whole application uses
    the same configured logger (see ADR 0022).
    """
    return _request_logging_service

def get_error_tracking_service() -> ErrorTrackingService:
    """
    Return the ErrorTrackingService, a single shared instance
    so captured errors across the whole application land in
    the same bounded in-memory store (see ADR 0023).
    """
    return _error_tracking_service

def get_create_job_service() -> CreateJobService:
    """
    Return CreateJobService.
    """

    return CreateJobService(
        job_repository=_job_repository,
        record_job_events_service=_record_job_events_service,
    )


def get_record_scenario_run_service() -> RecordScenarioRunService:
    """
    Return RecordScenarioRunService (ADR 0114, slice 4, rule 6).

    Built from the same module level repositories as the recorders and
    the recovery paths, so it reads the rows those write.
    """

    return RecordScenarioRunService(
        job_repository=_job_repository,
        event_repository=_event_repository,
        lease_reclaim_repository=_lease_reclaim_repository,
        lease_refusal_repository=_lease_refusal_repository,
        scenario_run_repository=_scenario_run_repository,
    )


def get_get_job_service() -> GetJobService:
    """
    Return GetJobService.
    """

    return GetJobService(
        job_repository=_job_repository,
    )

def get_retry_job_service() -> RetryJobService:
    """
    Return RetryJobService.
    """

    return RetryJobService(
        job_repository=_job_repository,
    )

def get_cancel_job_service() -> CancelJobService:
    """
    Return CancelJobService.
    """

    return CancelJobService(
        job_repository=_job_repository,
    )

def get_worker_heartbeat_service() -> WorkerHeartbeatService:
    """
    Return WorkerHeartbeatService.
    """

    return WorkerHeartbeatService(
        worker_repository=_worker_repository,
    )

def get_get_job_history_service() -> GetJobHistoryService:
    """
    Return GetJobHistoryService.
    """

    return GetJobHistoryService(
        event_repository=_event_repository,
    )


def get_list_queued_jobs_service() -> ListQueuedJobsService:
    """
    Return ListQueuedJobsService.
    """

    return ListQueuedJobsService(
        job_repository=_job_repository,
    )


def get_list_jobs_service() -> ListJobsService:
    """
    Return ListJobsService.
    """

    return ListJobsService(
        job_repository=_job_repository,
    )


def get_list_workers_service() -> ListWorkersService:
    """
    Return ListWorkersService.
    """

    return ListWorkersService(
        worker_repository=_worker_repository,
    )


def get_record_job_events_service() -> RecordJobEventsService:
    """
    Return RecordJobEventsService.
    """

    return _record_job_events_service

def get_list_events_service() -> ListEventsService:
    """
    Return ListEventsService.
    """

    return ListEventsService(
        event_repository=_event_repository,
    )
def get_list_offline_nodes_service() -> ListOfflineNodesService:
    """
    Return ListOfflineNodesService.
    """

    return ListOfflineNodesService(
        node_repository=_node_repository,
    )


def get_create_node_service() -> CreateNodeService:
    """
    Return CreateNodeService.
    """

    return CreateNodeService(
        node_repository=_node_repository,
    )


def get_get_node_service() -> GetNodeService:
    """
    Return GetNodeService.
    """

    return GetNodeService(
        node_repository=_node_repository,
    )
def get_remove_offline_node_service() -> RemoveOfflineNodeService:
    """
    Return RemoveOfflineNodeService.
    """

    return RemoveOfflineNodeService(
        node_repository=_node_repository,
    )
def get_drain_node_service() -> DrainNodeService:
    """
    Return DrainNodeService.
    """

    return DrainNodeService(
        node_repository=_node_repository,
    )

def get_cluster_utilization_service() -> ClusterUtilizationService:
    """
    Return ClusterUtilizationService.
    """

    return ClusterUtilizationService(
        node_repository=_node_repository,
    )


def get_heartbeat_node_service() -> HeartbeatNodeService:
    """
    Return HeartbeatNodeService.
    """

    return HeartbeatNodeService(
        node_repository=_node_repository,
    )


def get_list_nodes_service() -> ListNodesService:
    """
    Return ListNodesService.
    """

    return ListNodesService(
        node_repository=_node_repository,
    )


def get_cluster_health_service() -> ClusterHealthService:
    """
    Return ClusterHealthService.
    """

    return ClusterHealthService(
        node_repository=_node_repository,
    )


def get_cluster_capacity_service() -> ClusterCapacityService:
    """
    Return ClusterCapacityService.
    """

    return ClusterCapacityService(
        node_repository=_node_repository,
    )


def get_get_worker_service() -> GetWorkerService:
    """
    Return GetWorkerService.
    """

    return GetWorkerService(
        worker_repository=_worker_repository,
    )


def get_get_lease_for_worker_service() -> GetLeaseForWorkerService:
    """
    Return GetLeaseForWorkerService.
    """

    return GetLeaseForWorkerService(
        lease_repository=_lease_repository,
    )


def get_start_job_service() -> StartJobService:
    """
    Return StartJobService.
    """

    return StartJobService(
        worker_repository=_worker_repository,
        job_repository=_job_repository,
        lease_repository=_lease_repository,
        node_repository=_node_repository,
        record_job_events_service=_record_job_events_service,
    )


def get_renew_lease_service() -> RenewLeaseService:
    """
    Return RenewLeaseService.
    """
    return _renew_lease_service


def get_report_job_outcome_service() -> ReportJobOutcomeService:
    """
    Return ReportJobOutcomeService.
    """
    return _report_job_outcome_service


def get_create_worker_service() -> CreateWorkerService:
    """
    Return CreateWorkerService.
    """

    return CreateWorkerService(
        worker_repository=_worker_repository,
        job_repository=_job_repository,
        lease_repository=_lease_repository,
        node_repository=_node_repository,
        record_lease_reclaim_service=_record_lease_reclaim_service,
    )


def get_register_worker_service() -> RegisterWorkerService:
    """
    Return RegisterWorkerService.
    """

    return RegisterWorkerService(
        worker_repository=_worker_repository,
    )


def get_cluster_tick_service() -> ClusterTickService:
    """
    Return the ClusterTickService, the single entry point
    the background loop calls to drive the cluster forward.
    """

    return _cluster_tick_service


def get_create_api_key_service() -> CreateApiKeyService:
    """
    Return CreateApiKeyService.
    """

    return CreateApiKeyService(
        api_key_repository=_api_key_repository,
        tenant_repository=_tenant_repository,
    )


def get_resolve_tenant_service() -> ResolveTenantService:
    """
    Return ResolveTenantService.
    """

    return ResolveTenantService(_tenant_repository)


def get_revoke_api_key_service() -> RevokeApiKeyService:
    """
    Return RevokeApiKeyService.
    """

    return RevokeApiKeyService(
        api_key_repository=_api_key_repository,
    )


def get_list_issued_api_keys_service() -> ListIssuedApiKeysService:
    """
    Return ListIssuedApiKeysService.
    """

    return ListIssuedApiKeysService(
        api_key_repository=_api_key_repository,
    )


def get_authenticate_api_key_service() -> AuthenticateApiKeyService:
    """
    Return AuthenticateApiKeyService, used by require_api_key
    (see app/presentation/auth.py) to gate protected routes.
    """

    return AuthenticateApiKeyService(
        api_key_repository=_api_key_repository,
    )
