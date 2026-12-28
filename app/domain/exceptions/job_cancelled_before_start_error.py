from __future__ import annotations

from app.domain.exceptions.worker_job_mismatch_error import (
    WorkerJobMismatchError,
)
from app.domain.value_objects.job_id import JobId


class JobCancelledBeforeStartError(WorkerJobMismatchError):
    """
    Raised when a worker tries to start a job that was cancelled after it
    was handed to the worker (ADR 0130).

    It is a mismatch: the worker no longer holds a job it can start. It
    answers 409 like one, and an agent treats that as a stale view and
    returns to its poll loop without running the job.
    """

    def __init__(self, job_id: JobId) -> None:
        super().__init__(
            f"Job '{job_id}' was cancelled before it started."
        )
