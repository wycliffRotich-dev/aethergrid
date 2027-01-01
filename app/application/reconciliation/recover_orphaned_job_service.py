from __future__ import annotations

import copy
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app.application.services.job_execution_support import (
    reclaim_job,
    unschedule_job,
)
from app.application.services.record_job_events_service import (
    RecordJobEventsService,
)
from app.domain.entities.job import Job
from app.domain.entities.lease import DEFAULT_LEASE_DURATION
from app.domain.enums.job_status import JobStatus
from app.domain.repositories.job_repository import JobRepository
from app.domain.repositories.lease_repository import LeaseRepository
from app.domain.repositories.node_repository import NodeRepository
from app.domain.repositories.worker_repository import WorkerRepository

logger = logging.getLogger(__name__)

# A job in these states is held by an assignment, which always has a lease
# or a worker holding the job once the scheduler's tick has handed it over.
_ASSIGNED = frozenset({JobStatus.SCHEDULED, JobStatus.RUNNING, JobStatus.CANCELLING})

# A healthy assignment is never without both a lease and a worker for
# longer than a moment, so a lease duration without either is decisive.
DEFAULT_ORPHAN_GRACE = DEFAULT_LEASE_DURATION


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class _Sighting:
    job: Job
    first_seen_at: datetime


def _same_lifecycle(
    first: Job,
    now: Job,
) -> bool:
    return (
        first.version == now.version
        and first.status == now.status
        and first.retry_count == now.retry_count
        and first.assigned_node_id == now.assigned_node_id
        and first.started_at == now.started_at
        and first.completed_at == now.completed_at
        and first.exit_code == now.exit_code
        and first.cancellation_requested_at == now.cancellation_requested_at
    )


class RecoverOrphanedJobService:
    """
    Recover RUNNING and CANCELLING jobs that no lease and no worker hold
    (ADR 0131).

    Both outcome paths release the lease, save the worker IDLE, then write
    the job. A crash between the release and the job write leaves the job
    RUNNING or CANCELLING with no lease and no worker holding it.
    Expired-lease recovery starts from leases and offline-node recovery
    from a worker's running job, so neither ever reaches it, and its node
    capacity stays allocated.

    The sweep reclaims such a job only once it has seen it orphaned,
    unchanged, on two passes at least the grace period apart. The first
    sighting is remembered in this process; a job that changed since, by
    its version or its lifecycle, starts its grace period again (ADR 0132).
    The reclaim goes through
    reclaim_job, fenced against the first sighting (ADR 0130), so an
    outcome or a new assignment that lands meanwhile wins, and the node is
    credited only when the reclaim's write lands. Two processes sweeping
    at once therefore still credit once, and a restart only delays a
    reclaim by one grace period.

    A CANCELLING orphan ends CANCELLED with no retry used (ADR 0031). A
    RUNNING orphan uses a retry, or fails once its retries are used up,
    as a dead worker's job does. A SCHEDULED orphan, left by a scheduler
    that stopped between its schedule write and the worker assignment,
    never ran: it is unscheduled the way the scheduler unschedules a job
    no worker took, with no retry used (ADR 0131 slice 2).
    """

    def __init__(
        self,
        job_repository: JobRepository,
        worker_repository: WorkerRepository,
        lease_repository: LeaseRepository,
        node_repository: NodeRepository,
        record_job_events_service: RecordJobEventsService | None = None,
        grace: timedelta = DEFAULT_ORPHAN_GRACE,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._job_repository = job_repository
        self._worker_repository = worker_repository
        self._lease_repository = lease_repository
        self._node_repository = node_repository
        self._record_job_events_service = record_job_events_service
        self._grace = grace
        self._clock = clock
        self._sightings: dict[str, _Sighting] = {}

    def execute(
        self,
    ) -> None:
        """
        Run one pass of the sweep.
        """
        now = self._clock()

        held = {
            str(worker.running_job.id)
            for worker in self._worker_repository.list_across_tenants()
            if worker.running_job is not None
        }

        sightings: dict[str, _Sighting] = {}

        for job in self._job_repository.list_across_tenants():
            if job.status not in _ASSIGNED:
                continue

            key = str(job.id)

            if key in held:
                continue

            if self._lease_repository.get_by_job_id(job.id, job.tenant_id) is not None:
                continue

            first = self._sightings.get(key)

            if first is None or not _same_lifecycle(first.job, job):
                sightings[key] = _Sighting(copy.deepcopy(job), now)
                continue

            if now - first.first_seen_at < self._grace:
                sightings[key] = first
                continue

            self._recover(first.job)

        self._sightings = sightings

    def _recover(
        self,
        seen: Job,
    ) -> None:
        target = copy.deepcopy(seen)

        if target.is_scheduled():
            self._unschedule(target)
            return

        node = None

        if target.assigned_node_id is not None:
            node = self._node_repository.get_by_id(
                target.assigned_node_id,
                target.tenant_id,
            )

        logger.warning(
            "Job %s has had no lease and no worker for at least %s. "
            "Reclaiming it (ADR 0131).",
            target.id,
            self._grace,
        )

        reclaimed = reclaim_job(
            target,
            node,
            lease_repository=self._lease_repository,
            node_repository=self._node_repository,
            job_repository=self._job_repository,
            lease_already_deleted=True,
        )

        if not reclaimed:
            return

        if self._record_job_events_service is not None:
            self._record_job_events_service.record_for_job(
                target,
                event_type="JobCancelled" if target.is_cancelled() else "JobReclaimed",
            )

    def _unschedule(
        self,
        target: Job,
    ) -> None:
        if target.assigned_node_id is None:
            return

        logger.warning(
            "Job %s has been SCHEDULED with no lease and no worker for at "
            "least %s. Unscheduling it (ADR 0131).",
            target.id,
            self._grace,
        )

        unscheduled = unschedule_job(
            target,
            target.assigned_node_id,
            job_repository=self._job_repository,
            node_repository=self._node_repository,
        )

        if unscheduled is None:
            return

        if self._record_job_events_service is not None:
            self._record_job_events_service.record_for_job(
                unscheduled,
                event_type="JobUnscheduled",
            )
