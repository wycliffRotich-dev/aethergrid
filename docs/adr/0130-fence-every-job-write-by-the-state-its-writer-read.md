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

## Slices

1. The scheduler, schedule and unschedule. Done.
2. The start, in two parts.
   - 2a: the capacity token (Decision 5), used by reclaim_job's
     cancelled branch and by the scheduler for a cancelled job already
     stored on a node. Done.
   - 2b: persist_job_started, called by StartJobService and
     WorkerExecutionLoop. A start must not write RUNNING over a job
     cancelled after the scheduler handed it to a worker, and a refused
     start gives up the assignment at once: its own lease deleted by id
     (ADR 0034), worker IDLE, capacity returned through the token. Until
     it lands, a cancel that arrives after the scheduler's re-read and
     before the start can be written over by the start. The guard lists
     that write.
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
pytest -q tests/application/test_scheduler_loop_cancel_race.py tests/architecture/test_job_writes_are_fenced.py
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
