from __future__ import annotations

import copy

from app.domain.entities.job import Job
from app.domain.enums.job_status import JobStatus
from app.domain.repositories.job_repository import (
    JobRepository,
)
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.tenant_id import TenantId


class RetryJobService:
    """
    Requeue failed jobs that still
    have retries remaining.

    The retry writes QUEUED only over the FAILED job it read (ADR 0130),
    and is applied to a copy, so nothing changes before the write. In the
    in-memory repository the job read is the stored job.

    Only a retry moves a FAILED job, so a refused write means another
    retry handled the same failure first, and the job may have been
    scheduled, run and even failed again since. A retry is a request about
    the failure it saw, so the job is then returned as stored and is not
    retried a second time.
    """

    def __init__(
        self,
        job_repository: JobRepository,
    ) -> None:
        self._job_repository = job_repository

    def execute(
        self,
        job_id: JobId,
        tenant_id: TenantId,
    ) -> Job | None:
        """
        Retry a failed job if it still has
        retries remaining.

        Returns:
            The updated job if found in the tenant,
            otherwise None.
        """
        job = self._job_repository.get_by_id(
            job_id,
            tenant_id,
        )

        if job is None:
            return None

        if job.status != JobStatus.FAILED:
            return job

        if not job.can_retry():
            return job

        expected = copy.deepcopy(job)
        candidate = copy.deepcopy(job)
        candidate.retry()

        if self._job_repository.save_if_unchanged(candidate, expected):
            return candidate

        # Another retry handled this failure first (ADR 0130).
        return self._job_repository.get_by_id(
            job_id,
            tenant_id,
        )
