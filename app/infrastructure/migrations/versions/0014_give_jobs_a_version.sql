-- ADR 0132: every job carries a version, its optimistic concurrency token.
--
-- The repositories write 0 when they create a job and one more on every
-- later write, and a fenced write also requires the version it read. The
-- lifecycle fields alone cannot see a job that changed and changed back,
-- such as one unscheduled and scheduled again onto the same node.
--
-- A constant default makes this a catalog change on PostgreSQL 11 and
-- later: no table rewrite, only a brief ACCESS EXCLUSIVE lock. Every
-- existing job starts at version 0.
--
-- This migration only adds a column, so an older image keeps working after
-- a rollback (ADR 0071, decision 7). An older image writes without advancing
-- the version, and the fence still compares the lifecycle fields, so nothing
-- is weaker than before while both images run.

ALTER TABLE jobs ADD COLUMN version BIGINT NOT NULL DEFAULT 0;
