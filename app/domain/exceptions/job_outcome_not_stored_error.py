from __future__ import annotations

from app.domain.exceptions.worker_job_mismatch_error import (
    WorkerJobMismatchError,
)
from app.domain.value_objects.job_id import JobId


class JobOutcomeNotStoredError(WorkerJobMismatchError):
    """
    Raised when a reported outcome was not stored because the job is no
    longer the assignment that ran (ADR 0130): recovery reclaimed or failed
    it, or another writer finished it first.

    It is a mismatch: the worker no longer holds a job it can finish. It
    answers 409 like one, and an agent treats that as a stale view.
    """

    def __init__(self, job_id: JobId) -> None:
        super().__init__(
            f"The outcome of job '{job_id}' was not stored: the job was "
            "reclaimed or finished before it."
        )
