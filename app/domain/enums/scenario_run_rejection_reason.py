from __future__ import annotations

from enum import StrEnum


class ScenarioRunRejectionReason(StrEnum):
    """
    Why RecordScenarioRunService refused to record a run (ADR 0114,
    decision 5). Each value is one rule that did not hold. A missing job
    and a job of another tenant give the same value, NOT_FOUND, so a
    caller cannot learn that a job exists in another tenant (ADR 0064,
    point 5).
    """

    NOT_FOUND = "not_found"
    JOB_NOT_COMPLETED = "job_not_completed"
    NO_RECLAIM = "no_reclaim"
    RECLAIM_WRONG_JOB = "reclaim_wrong_job"
    RECLAIM_WRONG_PATH = "reclaim_wrong_path"
    NO_REFUSAL = "no_refusal"
    REFUSAL_WRONG_WORKER = "refusal_wrong_worker"
    REFUSAL_WRONG_JOB = "refusal_wrong_job"
    EVENTS_WRONG_COUNT = "events_wrong_count"
    EVENTS_TIED = "events_tied"
    EVENTS_OUT_OF_ORDER = "events_out_of_order"
    RECLAIMED_EVENT_TOO_EARLY = "reclaimed_event_too_early"
    ACQUIRED_EVENT_TOO_EARLY = "acquired_event_too_early"
    STATUS_NOT_409 = "status_not_409"
    BODY_MISMATCH = "body_mismatch"
    TIMES_INCONSISTENT = "times_inconsistent"
