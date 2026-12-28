from __future__ import annotations

import logging
import threading
from uuid import UUID

from app.application.services.job_execution_service import (
    JobExecutionService,
)
from app.application.services.job_execution_support import (
    give_up_cancelled_assignment,
    start_held_job,
)
from app.application.services.record_job_events_service import (
    RecordJobEventsService,
)
from app.application.services.release_lease_service import (
    ReleaseLeaseService,
)
from app.application.services.renew_lease_service import (
    RenewLeaseService,
)
from app.domain.entities.job import Job
from app.domain.entities.lease import DEFAULT_LEASE_DURATION
from app.domain.entities.worker import Worker
from app.domain.exceptions.lease_not_found_error import LeaseNotFoundError
from app.domain.exceptions.no_active_lease_error import (
    NoActiveLeaseError,
)
from app.domain.repositories.job_repository import (
    JobRepository,
)
from app.domain.repositories.lease_repository import (
    LeaseRepository,
)
from app.domain.repositories.node_repository import (
    NodeRepository,
)
from app.domain.repositories.worker_repository import (
    WorkerRepository,
)
from app.domain.value_objects.worker_id import (
    WorkerId,
)

logger = logging.getLogger(__name__)

# renew at roughly a third of the lease duration -- gives two missed
# heartbeats worth of margin before the lease actually lapses
RENEWAL_INTERVAL_SECONDS = DEFAULT_LEASE_DURATION.total_seconds() / 3


class WorkerExecutionLoop:
    """
    Executes one worker iteration.

    A worker renews its lease, actually executes its assigned
    job as a real subprocess, records the real outcome
    (success, failure, or timeout) on both the job and the
    worker, releases the node's allocated resources back to
    it, and finally releases the lease regardless of that
    outcome.

    Job execution can run far longer than a single lease
    period, so renewal can't just happen once up front --
    it has to keep happening in the background for the life of
    the subprocess. If a renewal ever comes back with
    LeaseNotFoundError, that means reconciliation already
    reclaimed this job out from under us, and whatever the
    subprocess eventually returns must not get persisted --
    someone else may already own it.

    The job reference is captured before calling
    worker.complete()/worker.fail(), since both clear
    worker.running_job as part of their own transition.
    Saving that captured reference afterward is what persists
    the job's final state and exit code.

    Releasing node resources happens here, since this loop is
    the production path a job's outcome flows through. Without
    it, every completed or failed job would leave its allocated
    resources on the node forever. A missing node is tolerated
    (job and worker state still persist) rather than treated as
    fatal, and it is logged at error level, because on Postgres a
    job's node is always in the job's tenant and a missing one
    means a mistake upstream (ADR 0075).
    """

    def __init__(
        self,
        worker_repository: WorkerRepository,
        job_repository: JobRepository,
        node_repository: NodeRepository,
        lease_repository: LeaseRepository,
        renew_lease_service: RenewLeaseService,
        release_lease_service: ReleaseLeaseService,
        job_execution_service: JobExecutionService,
        record_job_events_service: RecordJobEventsService | None = None,
        renewal_interval_seconds: float = RENEWAL_INTERVAL_SECONDS,
    ) -> None:
        self._worker_repository = worker_repository
        self._job_repository = job_repository
        self._node_repository = node_repository
        self._lease_repository = lease_repository
        self._renew_lease_service = renew_lease_service
        self._release_lease_service = release_lease_service
        self._job_execution_service = job_execution_service
        self._record_job_events_service = record_job_events_service
        self._renewal_interval_seconds = renewal_interval_seconds
    def execute(
        self,
        worker_id: WorkerId,
    ) -> None:
        """
        Execute one worker iteration.
        """
        # The one read that stays across tenants. The loop is handed a
        # worker id and nothing else, so the tenant is unknown until
        # the worker is loaded. Every read after this one uses the
        # worker's tenant (ADR 0075 decision 10).
        worker = self._worker_repository.get_by_id_across_tenants(
            worker_id,
        )

        if worker is None:
            raise ValueError(
                "Worker does not exist."
            )

        if worker.running_job is None:
            return

        job = worker.running_job

        # The tenant of this worker, read once. Every lease call below
        # passes it, so none of them can reach a lease in another
        # tenant (ADR 0075).
        tenant_id = worker.tenant_id

        # Captured once, up front, before this loop does anything
        # that assumes it still owns this job's lease. This is the
        # identity release_lease_service checks against at the end
        # (ADR 0034) -- without it, release only ever checked
        # "does this worker hold *a* lease", not "is it still *this*
        # lease", letting a stale loop steal a different, legitimately
        # reacquired lease for the same worker out from under whoever
        # actually holds it now.
        current_lease = self._lease_repository.get_by_worker_id(
            worker_id,
            tenant_id,
        )

        if current_lease is None:
            raise NoActiveLeaseError(worker_id)

        lease_id = current_lease.id

        # AssignWorkerService may have already started the job at
        # assignment time -- this loop runs every tick for as long as
        # a worker holds a running_job, so without this guard, a job
        # that's already RUNNING gets a second worker.start() call on
        # the very next tick and crashes on InvalidJobTransition,
        # forever, since the crash happens before the job can ever
        # reach a terminal state and clear running_job.
        if not job.is_running():
            # The start writes RUNNING only over the SCHEDULED job this
            # loop read, so a cancel that landed first is never written
            # over (ADR 0130). The jobs row must say RUNNING for the
            # whole real execution, or a concurrent cancel reads a stale
            # SCHEDULED row (ADR 0033).
            started = start_held_job(
                worker,
                self._job_repository,
            )

            if started is None:
                self._give_up_if_cancelled(
                    worker,
                    job,
                    lease_id,
                )
                return

            job = started

        stop_renewing = threading.Event()
        cancel_event = threading.Event()
        lost_lease: list[LeaseNotFoundError | NoActiveLeaseError] = []

        def keep_lease_alive() -> None:
            # wait() returns True once stop_renewing is set (we're
            # done executing), False on each timeout -- that's our
            # actual renew signal
            while not stop_renewing.wait(self._renewal_interval_seconds):
                try:
                    self._renew_lease_service.execute(
                        worker_id,
                        expected_lease_id=lease_id,
                        tenant_id=tenant_id,
                    )
                except (
                    LeaseNotFoundError,
                    NoActiveLeaseError,
                ) as exc:
                    # Either the lease on record is another one, or this
                    # worker holds none because reconciliation reclaimed
                    # the job. This loop no longer owns the job in both
                    # cases, so the thread records it and stops.
                    lost_lease.append(exc)
                    return

                # Cancellation delivery (ADR 0029): reuses this
                # same renewal cycle rather than a separate
                # channel. request_cancellation() runs on job, the
                # same object worker.running_job refers to, not a
                # freshly fetched copy -- that keeps it consistent
                # with what worker.cancel_job() will need once
                # execution actually stops. Guarded on
                # cancel_event itself so a second renewal tick
                # after the first doesn't call
                # request_cancellation() twice and raise on an
                # already-CANCELLING job.
                if not cancel_event.is_set():
                    current = self._job_repository.get_by_id(
                        job.id,
                        tenant_id,
                    )

                    if (
                        current is not None
                        and current.is_cancelling()
                    ):
                        # job (this loop's own in-memory copy)
                        # may already show CANCELLING here even
                        # though we haven't called
                        # request_cancellation() on it ourselves
                        # -- an in-memory repository can hand back
                        # the very same object a concurrent
                        # cancellation request already mutated,
                        # rather than a distinct copy the way a
                        # real database-backed repository would.
                        # Only transition it if it isn't already
                        # there; either way, the subprocess still
                        # needs to be signalled.
                        if not job.is_cancelling():
                            job.request_cancellation()

                        cancel_event.set()

        renewal_thread = threading.Thread(
            target=keep_lease_alive,
            daemon=True,
        )
        renewal_thread.start()

        try:
            result = self._job_execution_service.execute(
                command=job.command,
                timeout=job.execution_timeout,
                cancel_event=cancel_event,
            )
        finally:
            stop_renewing.set()
            renewal_thread.join()

        if lost_lease:
            # the subprocess result is real, but we've lost the right
            # to record it as canonical -- drop it on the floor rather
            # than risk stomping whoever reconciliation handed this to
            raise lost_lease[0]

        # The release is the fence. It runs before the worker and the job
        # change state and before any outcome event is recorded, so a
        # loop that lost its lease writes nothing about this job. If the
        # lease is gone or replaced, the release raises here.
        self._release_lease_service.execute(
            worker_id,
            lease_id,
            tenant_id=tenant_id,
        )

        if result.cancelled:
            worker.cancel_job(
                exit_code=result.exit_code,
            )

            outcome_event = "JobCancelled"
        elif result.succeeded:
            worker.complete(
                exit_code=result.exit_code,
            )

            outcome_event = "JobCompleted"
        else:
            worker.fail(
                exit_code=result.exit_code,
            )

            outcome_event = "JobFailed"

        # Persist the worker as IDLE *before* persisting the job's
        # terminal status. The lease was released above, before the
        # outcome was decided. Order matters here to avoid two races:
        #
        # 1. AssignWorkerService only treats a worker as assignable
        #    once it's saved with running_job cleared. If this
        #    worker's old lease is still present when that happens,
        #    a fresh assignment can race in and try to acquire a new
        #    lease for the same worker_id, hitting the
        #    leases_worker_id_key unique constraint.
        # 2. PostgresWorkerRepository reconstructs worker.running_job
        #    via a live join against the jobs table by running_job_id
        #    -- not a cached reference. If the job row is saved as
        #    COMPLETED before the worker row is saved with
        #    running_job_id cleared, any read of this worker in that
        #    window resolves a running_job that's already COMPLETED,
        #    and calling worker.start() on it raises
        #    InvalidJobTransition.
        self._worker_repository.save(
            worker,
        )

        if job.assigned_node_id is not None:
            released = self._node_repository.release(
                job.assigned_node_id,
                tenant_id,
                job.resources,
            )

            if not released:
                # On Postgres a job's node is always in the job's tenant,
                # and deleting a node clears the link, so this state means
                # a mistake upstream (ADR 0075 decision 14).
                logger.error(
                    "Job %s is assigned to node %s, but that node was not "
                    "found in tenant %s. The node release was skipped.",
                    job.id,
                    job.assigned_node_id,
                    tenant_id,
                )

        # The renewal thread's periodic check (keep_lease_alive)
        # is the only place this loop learns a cancellation was
        # requested. If a cancellation is persisted by a
        # concurrent CancelJobService call after the renewal
        # thread's last check but before the subprocess finishes
        # naturally, job (this loop's local copy) never learns
        # about it: stop_renewing.set() wakes the renewal thread
        # immediately, with no final check. ADR 0029 already
        # establishes that the outcome-decision race is
        # intentional -- a job finishing naturally before its
        # kill signal arrives correctly resolves to
        # COMPLETED/FAILED, not CANCELLED. This does not change
        # that. It only preserves the separate, narrower audit
        # fact that cancellation was ever requested, which
        # otherwise gets silently overwritten by this call's own
        # unconditional save. A direct field assignment, not a
        # state transition: cancellation_requested_at is a plain
        # timestamp, not a status this job is moving through.
        current = self._job_repository.get_by_id(job.id, tenant_id)

        if (
            current is not None
            and current.cancellation_requested_at is not None
            and job.cancellation_requested_at is None
        ):
            job.cancellation_requested_at = (
                current.cancellation_requested_at
            )

        self._job_repository.save(
            job,
        )

        # The outcome is stored first and the event is written last. A
        # failed event write then loses one event, and it cannot leave a
        # released lease with a job that is still RUNNING.
        if self._record_job_events_service is not None:
            self._record_job_events_service.record_for_job(
                job,
                event_type=outcome_event,
            )

    def _give_up_if_cancelled(
        self,
        worker: Worker,
        job: Job,
        lease_id: UUID,
    ) -> None:
        """
        Handle a start that was refused (ADR 0130).

        A job cancelled before it started is given up: this loop's own
        lease, then the worker, then the node capacity. A job changed in
        any other way, for example reclaimed by recovery, is not this
        loop's to touch, so the loop leaves it.
        """
        current = self._job_repository.get_by_id(
            job.id,
            job.tenant_id,
        )

        if current is None or not current.is_cancelled():
            return

        gave_up = give_up_cancelled_assignment(
            worker,
            current,
            lease_id,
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
