from __future__ import annotations

from typing import NoReturn

from app.application.services.job_execution_support import (
    give_up_cancelled_assignment,
    start_held_job,
)
from app.application.services.record_job_events_service import (
    RecordJobEventsService,
)
from app.domain.entities.worker import Worker
from app.domain.exceptions.job_cancelled_before_start_error import (
    JobCancelledBeforeStartError,
)
from app.domain.exceptions.worker_job_mismatch_error import (
    WorkerJobMismatchError,
)
from app.domain.exceptions.worker_not_found_error import (
    WorkerNotFoundError,
)
from app.domain.repositories.job_repository import JobRepository
from app.domain.repositories.lease_repository import LeaseRepository
from app.domain.repositories.node_repository import NodeRepository
from app.domain.repositories.worker_repository import (
    WorkerRepository,
)
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.tenant_id import TenantId
from app.domain.value_objects.worker_id import WorkerId


class StartJobService:
    """
    Application service responsible for confirming that a
    worker has actually begun executing the job assigned to
    it.

    Assignment (AssignWorkerService) only attaches a job to a
    worker; the job stays SCHEDULED until whatever is actually
    executing it, today the same process, eventually a real
    agent (ADR 0019), calls this to confirm execution has
    genuinely started. This is the transition that makes
    RUNNING mean what it says.

    The start writes RUNNING only over the SCHEDULED job the worker read
    (ADR 0130). A job cancelled after it was handed to the worker is not
    started: the assignment is given up and the caller gets
    JobCancelledBeforeStartError, which answers 409. Starting a job that
    is already RUNNING for this worker succeeds without a write, so an
    agent that retries a start whose answer was lost is not refused.
    """

    def __init__(
        self,
        worker_repository: WorkerRepository,
        job_repository: JobRepository,
        lease_repository: LeaseRepository,
        node_repository: NodeRepository,
        record_job_events_service: RecordJobEventsService | None = None,
    ) -> None:
        self._worker_repository = worker_repository
        self._job_repository = job_repository
        self._lease_repository = lease_repository
        self._node_repository = node_repository
        self._record_job_events_service = record_job_events_service

    def execute(
        self,
        worker_id: WorkerId,
        job_id: JobId,
        tenant_id: TenantId,
    ) -> Worker:
        """
        Transition the worker's currently held job to RUNNING.

        Raises:
            WorkerNotFoundError: the worker does not exist, or
                its node is in another tenant.
            WorkerJobMismatchError: the worker exists but does
                not currently hold job_id as its running_job, or
                the job is no longer waiting to start.
            JobCancelledBeforeStartError: the job was cancelled
                after it was handed to the worker. The assignment
                was given up, unless recovery owns it.
        """
        worker = self._worker_repository.get_by_id(
            worker_id,
            tenant_id,
        )

        # A worker belongs to the tenant of its node. One in
        # another tenant is a missing worker, and this runs before
        # the job check and every write (ADR 0073 Decision 4).
        if worker is None or worker.node.tenant_id != tenant_id:
            raise WorkerNotFoundError(worker_id)

        if (
            worker.running_job is None
            or worker.running_job.id != job_id
        ):
            raise WorkerJobMismatchError(
                f"Worker '{worker_id}' does not currently "
                f"hold job '{job_id}'."
            )

        # A retried start whose first answer was lost (ADR 0130).
        if worker.running_job.is_running():
            return worker

        started = start_held_job(
            worker,
            self._job_repository,
        )

        if started is None:
            self._refuse(worker, job_id, tenant_id)

        self._worker_repository.save(
            worker,
        )

        return worker

    def _refuse(
        self,
        worker: Worker,
        job_id: JobId,
        tenant_id: TenantId,
    ) -> NoReturn:
        current = self._job_repository.get_by_id(
            job_id,
            tenant_id,
        )

        if current is None or not current.is_cancelled():
            raise WorkerJobMismatchError(
                f"Worker '{worker.id}' cannot start job '{job_id}': "
                "the job is no longer waiting to start."
            )

        # Only this worker's own lease is a claim on the cleanup. A job
        # leased to another worker is that worker's assignment and is not
        # given up here (ADR 0034).
        lease = self._lease_repository.get_by_job_id(
            job_id,
            tenant_id,
        )

        if lease is not None and lease.worker_id == worker.id:
            gave_up = give_up_cancelled_assignment(
                worker,
                current,
                lease.id,
                lease_repository=self._lease_repository,
                worker_repository=self._worker_repository,
                job_repository=self._job_repository,
                node_repository=self._node_repository,
            )

            if gave_up and self._record_job_events_service is not None:
                self._record_job_events_service.record_for_job(
                    current,
                    event_type="JobCancelled",
                )

        raise JobCancelledBeforeStartError(job_id)
