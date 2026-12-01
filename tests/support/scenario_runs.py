from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from app.domain.entities.scenario_run import ScenarioRun
from app.domain.entities.tenant import DEFAULT_TENANT_ID
from app.domain.value_objects.job_id import JobId

RUN_START = datetime(2026, 12, 1, 4, 9, 43, 500000, tzinfo=UTC)


def make_scenario_run(**overrides: Any) -> ScenarioRun:
    """
    Build a ScenarioRun for a test, shaped like a real run: a lease of 30
    seconds renewed twice, a reclaim 0.2 seconds after it expired, a second
    lease 1.2 seconds later, completion 15 seconds after that and the
    refused renew 0.1 seconds after completion.

    Any field can be overridden by keyword. last_renewed_at follows
    lease_expires_at and lease_length_seconds unless it is overridden too,
    so a test that moves one of them still builds a consistent record.
    """
    job_created_at = RUN_START
    lease_acquired_at = job_created_at + timedelta(milliseconds=300)
    lease_expires_at = lease_acquired_at + timedelta(seconds=50)
    reclaimed_at = lease_expires_at + timedelta(milliseconds=200)
    second_lease_acquired_at = reclaimed_at + timedelta(milliseconds=1200)
    completed_at = second_lease_acquired_at + timedelta(seconds=15)
    refused_at = completed_at + timedelta(milliseconds=100)

    fields: dict[str, Any] = {
        "id": uuid4(),
        "tenant_id": DEFAULT_TENANT_ID,
        "job_id": JobId.new(),
        "lease_id": uuid4(),
        "lease_length_seconds": 30,
        "job_created_at": job_created_at,
        "lease_acquired_at": lease_acquired_at,
        "lease_expires_at": lease_expires_at,
        "reclaimed_at": reclaimed_at,
        "second_lease_acquired_at": second_lease_acquired_at,
        "completed_at": completed_at,
        "refused_at": refused_at,
        "stale_renew_status": 409,
        "stale_renew_body": '{"detail":"no active lease"}',
        "recorded_at": refused_at + timedelta(seconds=1),
    }
    fields.update(overrides)

    if "last_renewed_at" not in overrides:
        fields["last_renewed_at"] = fields["lease_expires_at"] - timedelta(
            seconds=fields["lease_length_seconds"],
        )

    return ScenarioRun(**fields)
