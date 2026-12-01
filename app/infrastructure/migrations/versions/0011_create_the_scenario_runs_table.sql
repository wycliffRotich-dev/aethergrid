-- ADR 0114: the record of one run of the lease scenario. It keeps the
-- times of the run, taken from rows, and the answer the API gave to the
-- stale renew.
--
-- This migration adds a table and one unique index on lease_reclaims, so
-- an older image keeps working after a rollback (ADR 0071, decision 7).
-- The index is true of every row that exists, because (tenant_id,
-- lease_id) is already unique there. It grants nothing. The public read
-- role has no privilege on this table.
--
-- The job key names the tenant, so the database refuses a record whose
-- job is missing or is in another tenant. The reclaim key names the
-- tenant, the lease and the job, so it also refuses a record whose
-- reclaim record is missing, is in another tenant or belongs to another
-- job. A record goes when its job or its reclaim record goes. One record
-- is kept for each job in a tenant.

CREATE UNIQUE INDEX IF NOT EXISTS lease_reclaims_tenant_lease_job_key
    ON lease_reclaims (tenant_id, lease_id, job_id);

CREATE TABLE IF NOT EXISTS scenario_runs (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL,
    job_id UUID NOT NULL,
    lease_id UUID NOT NULL,
    lease_length_seconds INTEGER NOT NULL,
    job_created_at TIMESTAMPTZ NOT NULL,
    lease_acquired_at TIMESTAMPTZ NOT NULL,
    last_renewed_at TIMESTAMPTZ NOT NULL,
    lease_expires_at TIMESTAMPTZ NOT NULL,
    reclaimed_at TIMESTAMPTZ NOT NULL,
    second_lease_acquired_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL,
    refused_at TIMESTAMPTZ NOT NULL,
    stale_renew_status INTEGER NOT NULL,
    stale_renew_body TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT scenario_runs_stale_renew_status_check
        CHECK (stale_renew_status = 409),
    CONSTRAINT scenario_runs_lease_length_check
        CHECK (lease_length_seconds > 0),
    CONSTRAINT scenario_runs_tenant_job_key
        UNIQUE (tenant_id, job_id),
    CONSTRAINT scenario_runs_job_same_tenant
        FOREIGN KEY (job_id, tenant_id)
        REFERENCES jobs (id, tenant_id)
        ON DELETE CASCADE,
    CONSTRAINT scenario_runs_reclaim_same_job
        FOREIGN KEY (tenant_id, lease_id, job_id)
        REFERENCES lease_reclaims (tenant_id, lease_id, job_id)
        ON DELETE CASCADE
);
