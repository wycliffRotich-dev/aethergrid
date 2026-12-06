from datetime import datetime

from pydantic import BaseModel


class ScenarioRunResponse(BaseModel):
    """
    The record of one run of the lease scenario, as POST /scenario-runs
    answers it (ADR 0114, slice 4).

    Every field of the record except the tenant, which is the caller's
    own and is never sent. Ids are text and times are in ISO form. Whether
    this call made the record is told by the status code (201 new, 200
    repeat), not by a field.
    """

    id: str
    job_id: str
    lease_id: str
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
