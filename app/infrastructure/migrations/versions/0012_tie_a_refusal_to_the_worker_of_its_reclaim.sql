-- ADR 0108: a refusal names the worker and the job of the reclaim record
-- of its lease. Before this migration the table only checked the tenant
-- and the lease, so a call made as another worker could write the refusal
-- of a lease that worker never held, and a row could name a job other than
-- the job of its reclaim record.
--
-- This migration adds one unique index and two keys, so an older image keeps
-- working after a rollback (ADR 0071, decision 7). The index is true of
-- every row that exists, because (tenant_id, lease_id) is already unique
-- there. An older image inserts with the same conflict target, and the only
-- inserts the new keys refuse are the ones for the wrong worker or the wrong
-- job, which are the rows that must not exist.
--
-- The keys are added NOT VALID. The database checks every row written or
-- changed from now on and does not check the rows that exist, so this
-- migration deletes and changes no row. A refusal goes when its reclaim
-- record goes. The job key uses the unique index that migration 0011 added.
-- The public read role has no privilege on either table, and this migration
-- grants nothing.

CREATE UNIQUE INDEX IF NOT EXISTS lease_reclaims_tenant_lease_worker_key
    ON lease_reclaims (tenant_id, lease_id, worker_id);

ALTER TABLE lease_refusals
    ADD CONSTRAINT lease_refusals_reclaim_same_worker
    FOREIGN KEY (tenant_id, lease_id, worker_id)
    REFERENCES lease_reclaims (tenant_id, lease_id, worker_id)
    ON DELETE CASCADE
    NOT VALID;

ALTER TABLE lease_refusals
    ADD CONSTRAINT lease_refusals_reclaim_same_job
    FOREIGN KEY (tenant_id, lease_id, job_id)
    REFERENCES lease_reclaims (tenant_id, lease_id, job_id)
    ON DELETE CASCADE
    NOT VALID;
