-- ADR 0114, decision 10: the public view of one recorded scenario run.
--
-- public_scenario_runs shows every column of scenario_runs except
-- tenant_id, named one by one. It runs with the rights of its owner, is
-- security_barrier and joins public_demo_scope on tenant_id, as the views
-- of migrations 0007 and 0010 do. It grants nothing to anyone:
-- scripts/grant_public_read.sql does that on the demo database, because
-- ADR 0097 refuses to migrate a database where the role already holds a
-- privilege. The public role has no privilege on scenario_runs, so a
-- column added to the table later is not public until a new migration
-- adds it to the view.
--
-- A row shows that a run was recorded from rows of the database. It does
-- not show that a process ran (ADR 0114).
--
-- This migration only adds a view, so an older image keeps working after
-- a rollback (ADR 0071, decision 7).

CREATE OR REPLACE VIEW public_scenario_runs WITH (security_barrier = true) AS
SELECT
    r.id,
    r.job_id,
    r.lease_id,
    r.lease_length_seconds,
    r.job_created_at,
    r.lease_acquired_at,
    r.last_renewed_at,
    r.lease_expires_at,
    r.reclaimed_at,
    r.second_lease_acquired_at,
    r.completed_at,
    r.refused_at,
    r.stale_renew_status,
    r.stale_renew_body,
    r.recorded_at
FROM scenario_runs r
JOIN public_demo_scope s ON s.tenant_id = r.tenant_id;
