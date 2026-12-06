from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID, uuid4

from app.domain.entities.event import Event
from app.domain.entities.lease import DEFAULT_LEASE_DURATION, utc_now
from app.domain.entities.scenario_run import ScenarioRun
from app.domain.enums.job_status import JobStatus
from app.domain.enums.lease_recovery_path import LeaseRecoveryPath
from app.domain.enums.lease_refusal_operation import LeaseRefusalOperation
from app.domain.enums.lease_refusal_reason import LeaseRefusalReason
from app.domain.enums.scenario_run_rejection_reason import (
    ScenarioRunRejectionReason as Reason,
)
from app.domain.exceptions.invalid_scenario_run import InvalidScenarioRun
from app.domain.exceptions.no_active_lease_error import NoActiveLeaseError
from app.domain.exceptions.scenario_run_rejected import ScenarioRunRejected
from app.domain.repositories.event_repository import EventRepository
from app.domain.repositories.job_repository import JobRepository
from app.domain.repositories.lease_reclaim_repository import (
    LeaseReclaimRepository,
)
from app.domain.repositories.lease_refusal_repository import (
    LeaseRefusalRepository,
)
from app.domain.repositories.scenario_run_repository import (
    ScenarioRunRepository,
)
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.tenant_id import TenantId
from app.domain.value_objects.worker_id import WorkerId

CREATED = "JobCreated"
ACQUIRED = "LeaseAcquired"
RECLAIMED = "JobReclaimed"
COMPLETED = "JobCompleted"

# The named events in the order of the scenario (ADR 0114, decision 5).
SCENARIO_ORDER = (CREATED, ACQUIRED, RECLAIMED, ACQUIRED, COMPLETED)

_COUNTS = {CREATED: 1, ACQUIRED: 2, RECLAIMED: 1, COMPLETED: 1}


def expected_stale_renew_body(worker_id: WorkerId) -> str:
    """
    The text of the answer that the renew route gives to a worker that
    holds no lease (ADR 0114, decision 6): the compact JSON object with the
    single key "detail", whose value is the message of NoActiveLeaseError
    for that worker. It is built from the exception class itself, so it
    cannot drift from the message the route sends.
    """
    return json.dumps(
        {"detail": str(NoActiveLeaseError(worker_id))},
        separators=(",", ":"),
        ensure_ascii=False,
    )


@dataclass(frozen=True, slots=True)
class ScenarioRunRecording:
    """
    The result of one call to record (ADR 0114, slice 4, rule 1).

    run is the record that is kept for the job. created is true exactly
    when that record is the one this call built, so only one of two calls
    at once reports it. Reading the repository before the save would race.
    """

    run: ScenarioRun
    created: bool


class RecordScenarioRunService:
    """
    Record one run of the lease scenario, read from rows (ADR 0114,
    decisions 2, 5 and 6).

    The caller gives the tenant of its key, the job, the lease and the
    status and body of the answer to the stale renew, and nothing else.
    Every time, the worker and the recovery path come from rows of that
    tenant. The run is recorded only when each rule of decision 5 holds,
    otherwise ScenarioRunRejected is raised with the reason code of the
    first rule that failed and nothing is recorded. A job that is missing
    and a job of another tenant give the same rejection.

    A call for a job that already has a record is checked like the first
    call and then returns the record that is kept. A failed read is not
    caught: it is raised and nothing is recorded.

    The lease length is DEFAULT_LEASE_DURATION at the time of recording,
    because the rows do not hold it. A run must be recorded under the same
    code that ran it.
    """

    def __init__(
        self,
        *,
        job_repository: JobRepository,
        event_repository: EventRepository,
        lease_reclaim_repository: LeaseReclaimRepository,
        lease_refusal_repository: LeaseRefusalRepository,
        scenario_run_repository: ScenarioRunRepository,
    ) -> None:
        self._job_repository = job_repository
        self._event_repository = event_repository
        self._lease_reclaim_repository = lease_reclaim_repository
        self._lease_refusal_repository = lease_refusal_repository
        self._scenario_run_repository = scenario_run_repository

    def record(
        self,
        *,
        tenant_id: TenantId,
        job_id: JobId,
        lease_id: UUID,
        stale_renew_status: int,
        stale_renew_body: str,
    ) -> ScenarioRunRecording:
        job = self._job_repository.get_by_id(job_id, tenant_id)
        if job is None:
            raise ScenarioRunRejected(Reason.NOT_FOUND)
        if job.status is not JobStatus.COMPLETED:
            raise ScenarioRunRejected(Reason.JOB_NOT_COMPLETED)

        reclaim = self._lease_reclaim_repository.get_by_lease_id(
            lease_id,
            tenant_id,
        )
        if reclaim is None or reclaim.tenant_id != tenant_id:
            raise ScenarioRunRejected(Reason.NO_RECLAIM)
        if reclaim.job_id != job.id:
            raise ScenarioRunRejected(Reason.RECLAIM_WRONG_JOB)
        if reclaim.recovered_by is not LeaseRecoveryPath.EXPIRED_LEASE:
            raise ScenarioRunRejected(Reason.RECLAIM_WRONG_PATH)

        refusal = next(
            (
                found
                for found in self._lease_refusal_repository.list_for_lease(
                    lease_id,
                    tenant_id,
                )
                if found.tenant_id == tenant_id
                and found.operation is LeaseRefusalOperation.RENEW
                and found.reason is LeaseRefusalReason.NO_ACTIVE_LEASE
            ),
            None,
        )
        if refusal is None:
            raise ScenarioRunRejected(Reason.NO_REFUSAL)
        if refusal.worker_id != reclaim.worker_id:
            raise ScenarioRunRejected(Reason.REFUSAL_WRONG_WORKER)
        if refusal.job_id != job.id:
            raise ScenarioRunRejected(Reason.REFUSAL_WRONG_JOB)

        named = self._named_events(job.id, tenant_id)
        if not self._counts_hold(named):
            raise ScenarioRunRejected(Reason.EVENTS_WRONG_COUNT)

        # The repositories promise no order, so the events are sorted here.
        # When two of them share a time the order cannot be proven.
        ordered = sorted(named, key=lambda event: event.occurred_at)
        times = [event.occurred_at for event in ordered]
        if len(set(times)) != len(times):
            raise ScenarioRunRejected(Reason.EVENTS_TIED)
        if tuple(event.event_type for event in ordered) != SCENARIO_ORDER:
            raise ScenarioRunRejected(Reason.EVENTS_OUT_OF_ORDER)

        created, first_acquired, reclaimed, second_acquired, completed = ordered

        if reclaimed.occurred_at < reclaim.reclaimed_at:
            raise ScenarioRunRejected(Reason.RECLAIMED_EVENT_TOO_EARLY)
        if first_acquired.occurred_at < reclaim.lease_acquired_at:
            raise ScenarioRunRejected(Reason.ACQUIRED_EVENT_TOO_EARLY)

        if stale_renew_status != 409:
            raise ScenarioRunRejected(Reason.STATUS_NOT_409)
        if stale_renew_body != expected_stale_renew_body(refusal.worker_id):
            raise ScenarioRunRejected(Reason.BODY_MISMATCH)

        try:
            run = ScenarioRun(
                id=uuid4(),
                tenant_id=tenant_id,
                job_id=job.id,
                lease_id=reclaim.lease_id,
                lease_length_seconds=int(DEFAULT_LEASE_DURATION.total_seconds()),
                job_created_at=created.occurred_at,
                lease_acquired_at=reclaim.lease_acquired_at,
                last_renewed_at=reclaim.lease_expires_at - DEFAULT_LEASE_DURATION,
                lease_expires_at=reclaim.lease_expires_at,
                reclaimed_at=reclaim.reclaimed_at,
                second_lease_acquired_at=second_acquired.occurred_at,
                completed_at=completed.occurred_at,
                refused_at=refusal.refused_at,
                stale_renew_status=stale_renew_status,
                stale_renew_body=stale_renew_body,
                recorded_at=utc_now(),
            )
        except InvalidScenarioRun as error:
            raise ScenarioRunRejected(Reason.TIMES_INCONSISTENT) from error

        self._scenario_run_repository.save(run)

        kept = self._scenario_run_repository.get_for_job(job.id, tenant_id)
        record = run if kept is None else kept
        return ScenarioRunRecording(run=record, created=record.id == run.id)

    def _named_events(
        self,
        job_id: JobId,
        tenant_id: TenantId,
    ) -> list[Event]:
        return [
            event
            for event in self._event_repository.list_by_aggregate(
                str(job_id),
                tenant_id,
            )
            if event.aggregate_type == "Job"
            and event.aggregate_id == str(job_id)
            and event.tenant_id == tenant_id
            and event.event_type in _COUNTS
        ]

    @staticmethod
    def _counts_hold(named: list[Event]) -> bool:
        counts = dict.fromkeys(_COUNTS, 0)
        for event in named:
            counts[event.event_type] += 1
        return counts == _COUNTS
