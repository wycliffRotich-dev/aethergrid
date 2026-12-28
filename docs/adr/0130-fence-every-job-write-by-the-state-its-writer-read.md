# ADR 0130: Fence Every Job Write by the State Its Writer Read

## Status

Proposed. Accepted when slice 5 lands and the guard in
tests/architecture/test_job_writes_are_fenced.py lists only the creation
of a job.

Related: ADR 0029, ADR 0092, ADR 0105, ADR 0128 and ADR 0129.

## Context

ADR 0128 fenced the cancel: CancelJobService writes only if the job is
still in the state it read. The other writers of a job still save
unconditionally, so they can write over a cancel. CANCELLED is terminal,
and a write over it brings back a job the user cancelled.

The scheduler shows it plainly. It reads the queue once per tick, so:

1. A job cancelled after that read was written back as SCHEDULED, placed
   on a node and run.
2. A job cancelled while the scheduler looked for a worker was written
   back as QUEUED by unschedule, and scheduled again on the next tick.
3. A job cancelled just after it was scheduled was still handed to a
   worker.

On the in-memory backend the same races wrote nothing over the cancel:
the scheduler held the stored object, saw it CANCELLED and raised
InvalidJobTransition, which ended the whole tick.

## Decision

1. Every job write goes through JobRepository.save_if_unchanged
   (ADR 0128), against the state its writer read. Creating a job is the
   one exception, since nothing is read before it.
2. Each writer defines what a refused write means for it. A refused write
   leaves the job as the other writer stored it, and gives back anything
   the writer took for it.
3. The scheduler, slice 1:
   - writes SCHEDULED and QUEUED through a fenced write on a copy of the
     job;
   - when the schedule write is refused, returns the node capacity it
     allocated, because the job was never stored on that node and nothing
     else would return it;
   - after a schedule write lands, reads the job again and hands a worker
     the stored job, not its own copy. A job that is no longer SCHEDULED
     gets no worker, and its capacity is returned, because a job with no
     lease and no worker is reached by no recovery path (ADR 0092);
   - treats an InvalidJobTransition on its own copy as a refused write.
4. A guard test reads app/ and counts every unconditional job save. The
   count must equal an exact list that shrinks with each slice. A new
   unconditional job write fails CI (ADR 0129), and so does fencing a
   listed write without taking it off the list.
5. A job holds its node's capacity while assigned_node_id is set, and the
   capacity is returned exactly once, by the writer whose fenced write
   clears it. Job.release_node clears the node of a CANCELLED job, and
   release_held_capacity returns the capacity only if that write lands.
   A writer whose write is refused returns nothing. The write comes
   before the release, so a crash between them under-reports free
   capacity, the safe direction (ADR 0092).
6. The start, slice 2b, in StartJobService and WorkerExecutionLoop:
   - start_held_job writes RUNNING through a fenced write on a copy of the
     job the worker holds, then hands the worker the stored job. A job
     that can no longer start, or a refused write, writes nothing;
   - a refused start of a CANCELLED job gives up the assignment by
     give_up_cancelled_assignment, in this order: the worker's own lease
     deleted by id, which is the claim on the cleanup (ADR 0034); the
     worker IDLE with no job; the capacity returned through the token. If
     the delete removes nothing, recovery took the lease and owns the
     cleanup, so nothing else is done. JobCancelled is recorded only when
     the assignment was given up;
   - StartJobService gives up only when the job's lease belongs to the
     calling worker, and answers JobCancelledBeforeStartError, a
     WorkerJobMismatchError that answers 409. The agent already treats
     409 as a stale view and goes back to polling without running the job;
   - a refused start of a job changed in any other way, for example
     reclaimed by recovery, changes nothing: StartJobService answers a
     mismatch and the loop leaves the job;
   - a start of a job already RUNNING for the calling worker succeeds
     without a write, so an agent that retries a start whose answer was
     lost is not refused.

## Slices

1. The scheduler, schedule and unschedule. Done.
2. The start, in two parts.
   - 2a: the capacity token (Decision 5), used by reclaim_job's
     cancelled branch and by the scheduler for a cancelled job already
     stored on a node. Done.
   - 2b: the fenced start in StartJobService and WorkerExecutionLoop,
     replacing persist_job_started (Decision 6). Done.
3. reclaim_job. Recovery must not write a reclaimed state over a job
   changed since recovery read it.
4. RetryJobService. A second concurrent retry must not write QUEUED over
   a job the first retry already moved on.
5. The outcome writes in ReportJobOutcomeService and
   WorkerExecutionLoop. ADR 0029 lets a finished job overwrite
   CANCELLING. That rule becomes an explicit check, and nothing may
   overwrite a terminal job.

## Consequences

- The scheduler can no longer bring back a cancelled job on any backend,
  and the in-memory scheduler no longer ends its tick on one.
- A job the scheduler does not schedule keeps no node capacity.
- A cancelled job's capacity is credited once, even when two paths
  release it at the same moment.
- The scheduler reads each job it schedules once more, one primary key
  read per job.
- A worker never runs a job cancelled before it started, on any backend,
  and the assignment is given up at once instead of waiting for its lease
  to expire. A start reads the job once more after its write.

## Not Claimed

- That a finished job may not overwrite CANCELLING. ADR 0029 allows it on
  purpose, and slice 5 keeps it as an explicit rule.
- That creating a job is fenced. Nothing is read before it.

## Alternatives Considered

- **Check the status in the scheduler just before each write.**
  Rejected. A check followed by a write leaves the same window. Only the
  conditional write closes it.
- **A database trigger that refuses any change to a terminal job.** Not
  chosen now. It would hold on Postgres only, the domain already owns the
  transitions, and every writer would have to catch it as an error. It
  stays an option as a second layer once every writer is fenced.
- **Fence every writer in one change.** Rejected. Each writer needs its
  own answer to what a refused write means, and one change per writer
  keeps each red, break and review small. The guard keeps the remaining
  writers visible in the code meanwhile.

## How to Verify

```bash
pytest -q tests/application/test_scheduler_loop_cancel_race.py \
  tests/application/test_cancelled_job_capacity_returned_once.py \
  tests/application/test_start_refuses_a_cancelled_job.py \
  tests/presentation/test_start_refuses_a_cancelled_job_api.py \
  tests/architecture/test_job_writes_are_fenced.py
```

## Progress

2026-12-28. Slice 1, the scheduler. Each race test runs on SQLite, which
rebuilds a job on every read as Postgres does, and on the in-memory
backend, which hands back the stored object. Each hooks its race point
with a real CancelJobService and checks that the hook fired. With main's
scheduler the six race tests give 6 failed: SQLite stores SCHEDULED or
QUEUED over CANCELLED or hands the cancelled job to a worker, and in
memory the tick raises InvalidJobTransition. The guard gives
1 failed against main's scheduler. With the fence, the race tests and
the guard give 7 passed. Four breaks by hand each fail exactly the
expected tests: a plain save in place of the fence fails the two SQLite
write-over cases, dropping the status check after the re-read fails both
right-after cases, dropping the release on a refused schedule fails both
capacity cases, and dropping the InvalidJobTransition catch fails both
in-memory cases. tests/architecture, tests/application and
tests/presentation give 1557 passed with the Postgres test database.
ruff and mypy are clean.

2026-12-28. Slice 2a, the capacity token. Designing the refused start for
slice 2b showed that nothing on a job recorded whether its capacity had
been returned. The scheduler, reclaim_job's cancelled branch and the
outcome writes each returned it on their own reasoning, and
RecoverOfflineNodeService reclaims a job that has no lease, so a second
credit was possible. With main's code the new and changed tests give 11
failed, 2 passed: two reclaim_job calls on one cancelled job credit its
node twice on both backends, the scheduler returns capacity but leaves
the cancelled job holding its node, and Job has no release_node. With the
token they give 13 passed. Five breaks by hand. A plain save in place of
the token write fails all four reclaim cases. The expected set named
three; the fourth, the in-memory second read of the same stored object,
fails too because the in-memory save stores the new object and leaves the
reader's object holding the node, so it acts as a stale copy, which is the
correct outcome. Dropping the check that the job still holds the node
fails that in-memory case alone. Dropping the token release after a
refused unschedule fails both unschedule cases, dropping it after the
re-read fails both right-after cases, and letting release_node clear a job
that is not CANCELLED fails both domain refusals. tests/architecture,
tests/domain, tests/application and tests/presentation give 1804 passed
with the Postgres test database, ADR 0092's capacity tests included.
ruff and mypy are clean.

2026-12-28. Slice 2b, the start. Each start test runs on the in-memory
backend and on Postgres, hooks its race point before the read, before the
write, or where recovery takes the lease, and uses a real cancel. With
main's code the start tests and the API test give 21 failed. Twelve are
TypeError: StartJobService takes no lease or node repository. Five show
the loop starting the subprocess of a job it does not own: a job cancelled
before the write or while recovery took the lease, on both backends, and a
job reclaimed behind the loop's back in memory. Three raise
InvalidJobTransition from CANCELLED to RUNNING: the loop's before-read
case on both backends and the API, which answers 500. One raises it from
FAILED to RUNNING, the reclaimed job on Postgres. The service's
before-read case failed only with the TypeError, and no break targets it;
the loop's before-read case covers the same refused start and failed for
the race itself. With the fence the start tests, the API test, the guard
and the existing start API tests give 27 passed. Six breaks by hand each
fail exactly the expected tests. A plain save in place of the fenced
start fails the before-write and lease cases of the service and the loop
on both backends, and the two reclaimed-job cases in memory only: on
Postgres the worker's job is read fresh as FAILED and cannot start, while
in memory the worker still holds its SCHEDULED copy, so the plain save
writes RUNNING over FAILED. Ignoring whether the lease delete removed
anything fails the loop's lease case on both backends. Giving up a job
leased to another worker fails that case on both backends. Treating any
refused start as cancelled fails the service's and the loop's
reclaimed-job cases on both backends, one break each. Dropping the
already-running check fails the retried start on both backends. The guard
list drops job_execution_support.py from 2 to 1. tests/architecture,
tests/domain, tests/application, tests/presentation and tests/scripts give
2559 passed with the Postgres test database. ruff and mypy are clean.
