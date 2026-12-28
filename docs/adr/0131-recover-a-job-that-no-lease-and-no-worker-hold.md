# ADR 0131: Recover a Job That No Lease and No Worker Hold

## Status

Proposed. Accepted when slice 2 lands and SCHEDULED orphans are
recovered too.

Related: ADR 0011, ADR 0031, ADR 0064, ADR 0075, ADR 0092 and ADR 0130.

## Context

Reconciliation runs three services: MarkDeadWorkersService changes worker
status only, RecoverExpiredLeaseService starts from leases, and
RecoverOfflineNodeService starts from a worker's running job. Nothing in
app/ lists active jobs, and Job.has_timed_out is never called.

Both outcome paths, ReportJobOutcomeService and WorkerExecutionLoop,
release the lease, save the worker IDLE, then write the job. A crash, a
deploy or a database failure between the release and the job write
leaves the job RUNNING or CANCELLING with no lease and no worker holding
it. No recovery path reaches it: it stays active forever, its node
capacity stays allocated, and the user sees a job that never ends. An
agent that retries after a 500 cannot repair it, because its retry finds
the lease already released and is answered 409.

The scheduler has the same shape of window between its schedule write
and the worker assignment, which leaves a SCHEDULED job with no lease and
no worker holding its capacity.

## Decision

1. RecoverOrphanedJobService is the fourth reconciliation step and runs
   last, so expired-lease and offline-node recovery keep precedence.
2. A job is an orphan when it is RUNNING or CANCELLING, no lease exists
   for it, and no worker's running job is it.
3. The sweep reclaims an orphan only once it has seen it orphaned,
   unchanged, on two passes at least the grace period apart. The first
   pass records a snapshot. A job whose lifecycle changed since starts its
   grace period again. The grace period is the lease duration: a healthy
   assignment is never without both a lease and a worker for longer than
   a moment.
4. The reclaim goes through reclaim_job, fenced against the first
   snapshot (ADR 0130 Decision 7). An outcome or a new assignment that
   lands meanwhile wins, and the node is credited only when the reclaim's
   write lands, so it is credited once even when two processes sweep at
   the same moment.
5. A CANCELLING orphan ends CANCELLED with no retry used (ADR 0031). A
   RUNNING orphan uses a retry, or fails once its retries are used up, as
   a dead worker's job does.
6. A reclaim logs a warning and records JobReclaimed or JobCancelled,
   taken from the job as written. A refused reclaim records nothing.
7. The first sightings live in the sweep's process. The sweep reads every
   job and every worker across tenants, so it is added to the
   across-tenants callers with its reason (ADR 0064 point 4, ADR 0075
   decision 10), pinned to its two calls.

## Slices

1. RUNNING and CANCELLING orphans, left by an outcome that stopped
   between the lease release and the job write. Done.
2. SCHEDULED orphans, left by a scheduler that stopped between its
   schedule write and the worker assignment. Such a job never ran, and a
   job's default is no retries, so a reclaim would fail a job that was
   never given a chance. It is unscheduled instead: back to QUEUED, its
   node cleared and its capacity returned, with a fenced write.

## Consequences

- A job stranded by an interrupted outcome is reclaimed, and its node
  capacity returned, at most two sweep passes after the grace period.
- The sweep reads every active job and every worker once per pass, and
  every orphan's lease once. That is one more fleet-wide read per
  reconciliation pass.

## Not Claimed

- That an orphan is recovered at once. It waits at least the grace
  period, which is what keeps the sweep from racing a healthy outcome
  between its lease release and its job write.
- That a restart keeps the first sightings. A restart only delays a
  reclaim by one grace period; it never causes a wrong one, because the
  reclaim is fenced.

## Alternatives Considered

- **Make the outcome one transaction, lease delete and job write
  together.** Not chosen now. It closes the window at its source, but the
  repositories run on an autocommit pool with no unit of work, so it is a
  cross-cutting persistence change, and it would not cover the
  scheduler's window.
- **Write the job before releasing the lease.** Rejected. It reverses the
  lease fence of ADR 0011 and ADR 0036 that every outcome path relies on.
- **Reclaim on the first sighting, using a timestamp.** Rejected. A job
  has no last-changed field, and one sighting can race the moment between
  a healthy outcome's lease release and its job write. Two sightings and
  the fence make that race harmless.
- **Use Job.has_timed_out.** Rejected. It measures the run against its
  execution timeout, which can be hours, and says nothing about whether
  anything still holds the job.

## How to Verify

```bash
pytest -q tests/application/reconciliation/test_recover_orphaned_job_service.py \
  tests/presentation/test_orphan_sweep_wiring.py \
  tests/application/reconciliation/test_reconciliation_loop.py \
  tests/application/test_across_tenants_callers.py
```

## Progress

2026-12-28. Slice 1, RUNNING and CANCELLING orphans. Eight tests, each on
the in-memory backend and on Postgres, put the job in the state an
interrupted outcome leaves and move the sweep's clock. Run against an
untouched worktree of main, the two new test files fail because the
service does not exist, and the updated loop test fails because main's
ReconciliationLoop takes no fourth service. With the sweep, the new
tests, the wiring test, the loop test and the reconciliation tests give
67 passed. Eight breaks by hand each fail exactly the expected tests.
Reclaiming before the grace period fails the grace test on both
backends. Not starting the grace period again after a change fails the
cancel-between-passes test on both backends. Ignoring a worker that holds
the job fails that test on both backends, and ignoring a lease fails its
test on both backends. Taking the event from anything but the job as
written fails the cancelling test and the cancel-between-passes test on
both backends. Recording an event for a refused reclaim fails the
outcome-during-reclaim test on both backends. A loop that does not run
the sweep fails the loop test, and a sweep not wired into the API's loop
fails the wiring test. The first full suite run gave 1 failed:
test_only_known_callers_use_across_tenants_reads, because the sweep reads
jobs and workers across tenants and was not yet listed. It is listed now,
with its reason, pinned to its two calls. tests/architecture,
tests/domain, tests/application, tests/presentation and tests/scripts give
2618 passed with the Postgres test database. ruff and mypy are clean.
