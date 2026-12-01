from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from app.domain.exceptions.invalid_scenario_run import InvalidScenarioRun
from app.domain.value_objects.job_id import JobId
from app.domain.value_objects.tenant_id import TenantId


@dataclass(frozen=True, slots=True)
class ScenarioRun:
    """
    The record of one run of the lease scenario (ADR 0114).

    The eight times come from rows (the events of the job, the record of
    the reclaimed lease and the record of the refused renew), never from
    the caller. last_renewed_at is lease_expires_at minus the lease
    length, because an acquire and a renew both set the expiry to the
    time of the call plus that length. stale_renew_status and
    stale_renew_body are the answer the API gave to the stale renew.

    Immutable. A record is written once and never changed.
    """

    id: UUID
    tenant_id: TenantId
    job_id: JobId
    lease_id: UUID
    lease_length_seconds: int
    job_created_at: datetime
    lease_acquired_at: datetime
    last_renewed_at: datetime
    lease_expires_at: datetime
    reclaimed_at: datetime
    second_lease_acquired_at: datetime
    completed_at: datetime
    refused_at: datetime
    stale_renew_status: int
    stale_renew_body: str
    recorded_at: datetime

    def __post_init__(self) -> None:
        chain = (
            ("job_created_at", self.job_created_at),
            ("lease_acquired_at", self.lease_acquired_at),
            ("last_renewed_at", self.last_renewed_at),
            ("lease_expires_at", self.lease_expires_at),
            ("reclaimed_at", self.reclaimed_at),
            ("second_lease_acquired_at", self.second_lease_acquired_at),
            ("completed_at", self.completed_at),
            ("refused_at", self.refused_at),
            ("recorded_at", self.recorded_at),
        )
        for name, value in chain:
            if value.tzinfo is None or value.utcoffset() is None:
                raise InvalidScenarioRun(f"{name} has no time zone")
        if self.lease_length_seconds <= 0:
            raise InvalidScenarioRun("the lease length is not positive")
        if self.stale_renew_status != 409:
            raise InvalidScenarioRun("the stale renew status is not 409")
        length = timedelta(seconds=self.lease_length_seconds)
        if self.last_renewed_at != self.lease_expires_at - length:
            raise InvalidScenarioRun(
                "last_renewed_at is not lease_expires_at minus the lease length"
            )
        if self.last_renewed_at <= self.lease_acquired_at:
            raise InvalidScenarioRun(
                "last_renewed_at is not later than lease_acquired_at"
            )
        for (earlier, before), (later, after) in zip(chain, chain[1:], strict=False):
            if after < before:
                raise InvalidScenarioRun(f"{later} is earlier than {earlier}")
