# ADR 0132: Give Every Job a Version

## Status

Accepted. Both slices landed.

Related: ADR 0071, ADR 0128, ADR 0130 and ADR 0131.

## Context

ADR 0128 fenced a job write on seven lifecycle fields, and ADR 0130
fenced every job write but the creation of a job that way. The fields
cannot tell a job that never changed from one that changed and changed
back: unschedule() followed by assign_to() on the same node returns all
seven to their earlier values.

ADR 0130 Decision 7 accepted that limit because every recovery path then
reached a job through a worker's lease or running job, which exist only
after the job was handed over. ADR 0131 added the orphan sweep, which
reaches a SCHEDULED job through neither. When no worker is idle the
scheduler unschedules a job and schedules it again on a later tick. A
sweep that saw it SCHEDULED on one pass and again a grace period later
read it as stranded for the whole period and unscheduled it, even when
the scheduler had placed it a moment before and was about to hand it to
a worker. A test that does exactly this failed on main on the in-memory
backend and on PostgreSQL.

## Decision

1. Every job carries a version: Job.version, an integer, 0 for a new job.
   It is the aggregate's optimistic concurrency token. The repositories
   set it on every read and advance it on every write. No method on Job
   changes it, and it is not part of the job's value, so two jobs that
   differ only in version compare equal.
2. save writes 0 when it creates a job and one more than the stored
   version when it replaces one, and sets job.version to what it wrote.
3. save_if_unchanged requires the stored version to equal
   expected.version, as well as the seven lifecycle fields. When the write
   lands it advances the stored version by one and sets job.version to it,
   so a caller that goes on from the job it wrote, as the scheduler does
   when it tries the next node, holds the current version. A refused write
   changes no version.
4. The seven lifecycle fields stay in the fence. An older image writes
   without advancing the version, so during a rolling deploy the version
   alone would miss its writes. With both, nothing is weaker than before
   while the two images run.
5. PostgreSQL gets the column through migration 0014, BIGINT NOT NULL
   DEFAULT 0. A constant default is a catalog change with no table
   rewrite, every existing job starts at 0, and the migration only adds a
   column, so an older image keeps working after a rollback (ADR 0071,
   decision 7). SQLite adds the same column on start, idempotently, as it
   added the tenant and the execution timeout. The in-memory repository
   keeps it on the stored job.
6. Every place that builds a Job from a row reads the version: the two
   job repositories and the worker repository, which rebuilds a worker's
   running job from the jobs row. A running job rebuilt without it would
   have its fenced start refused.
7. The version is classified as the fence's own token, next to the fenced
   lifecycle fields and the fields fixed at creation, so the guard that
   every Job field is accounted for still fails on the next unclassified
   field.

## Slices

1. Storage, Decisions 1 to 7. With it the sweep's stale write over a job
   scheduled again is refused by the version, and the job is left alone.
   Done.
2. The sweep compares the version when it checks a sighting, so a job
   that changed and changed back starts its grace period again instead of
   meeting a refused write and a warning that it was stranded. Done.

## Consequences

- No fenced job write lands over a job that changed since its writer read
  it, even when the change was undone.
- Every job write writes one more column. save reads the version back
  with RETURNING, and save_if_unchanged computes it.
- A writer that held a job across another writer's write now has its own
  write refused even when nothing it fences on differs. That is the point
  of the change.

## Not Claimed

- That an older image advances the version. It does not, and Decision 4
  keeps the lifecycle fields for that window.

## Alternatives Considered

- **Stamp a scheduled_at time in assign_to.** Rejected. It closes this
  one case, needs a migration all the same, and leaves every other change
  that can be undone to be found one by one.
- **Compare every column in the fence.** Rejected. The columns the fence
  does not compare never change after creation (ADR 0128), so comparing
  them adds nothing, and it still cannot see a change that was undone.
- **Let the sweep read the workers and leases again just before its
  write.** Rejected. It narrows the window without closing it, and it does
  nothing for any other writer.

## How to Verify

```bash
pytest -q tests/infrastructure/repositories/test_in_memory_job_repository_save_if_unchanged.py \
  tests/infrastructure/repositories/test_sqlite_job_repository_save_if_unchanged.py \
  tests/infrastructure/repositories/test_postgres_job_repository_save_if_unchanged.py \
  tests/infrastructure/repositories/test_postgres_worker_repository_job_version.py \
  tests/infrastructure/repositories/test_job_fence_fields.py \
  tests/infrastructure/test_job_version_migration.py \
  tests/domain/test_job_version.py \
  tests/application/reconciliation/test_recover_orphaned_job_service.py
```

## Progress

2027-01-01. Slice 1, storage. Five contract tests run on the in-memory,
SQLite and PostgreSQL repositories, one test rebuilds a worker's running
job on PostgreSQL, three domain tests pin the version on Job, four tests
check migration 0014, and the sweep test that showed the gap runs on the
in-memory backend and on PostgreSQL. Run against an untouched worktree of
main, the two fence tests on all three backends and the sweep test on
both give 8 failed, each an assertion: main writes the stale job over one
that changed and changed back, and its sweep unschedules a job scheduled
again since its first sighting. With the fix, the first run of the wider
tests failed one guard, test_every_job_field_is_fenced_or_declared_fixed,
because version is neither a fenced lifecycle field nor fixed at creation.
The contract now names it as the fence's own token (Decision 7), and the
guard counts it. With the PostgreSQL test database migrated to 0014, the
slice's tests and the guard give 115 passed in 49.83s, and tests/architecture,
tests/domain, tests/infrastructure/repositories, the reconciliation tests
and the fenced-write application tests give 951 passed in 329.31s (0:05:29). The migration tests
at the root of tests/infrastructure, which build the schema for every
test, run in CI with the rest of the suite. Seven breaks by hand each fail
exactly the expected tests, all on assertions. Dropping the version from
the in-memory fence fails its two fence tests and the in-memory sweep
test, and dropping it from the PostgreSQL fence fails its two fence tests
and the PostgreSQL sweep test. Making the SQLite version check always true
fails its two fence tests. Rebuilding a worker's running job without its
version fails the worker test. Not setting the version on a job whose
PostgreSQL write landed fails the landed-write test. An in-memory save
that never advances the version fails four of its contract tests. Making
the version part of the job's value fails the equality test. ruff, run
with no cache, and mypy are clean.

2027-01-01. Slice 2, the sweep's sighting. One test, on the in-memory
backend and on PostgreSQL, lets the scheduler unschedule a sighted
SCHEDULED job and schedule it again on the same node, then moves the
sweep's clock. Run against an untouched worktree of main it gives
2 failed, 22 deselected in 1.63s, each the test's own assertion: main's sweep still called
the job stranded at the next pass and logged that it was unscheduling it,
met a refused write, and then counted a new grace period from that pass
instead of from the change. With the sighting comparing the version, the
sweep's tests give 24 passed in 14.40s. Dropping the version from the sighting fails
the new test on both backends, on its assertions. ruff, run with no
cache, and mypy are clean.
