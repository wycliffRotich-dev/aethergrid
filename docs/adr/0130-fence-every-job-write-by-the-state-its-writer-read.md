# ADR 0130: Fence Every Job Write by the State Its Writer Read

## Status

Accepted. Slice 5 landed, and the guard in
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
5. A job holds its node's capacity while assigned_node_id is set and it is
   SCHEDULED, RUNNING or CANCELLING, or CANCELLED with no cancel request,
   and the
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
7. Recovery, slice 3, in reclaim_job:
   - the reclaim is applied to a copy and written with a fenced write. The
     node's capacity is released only after that write lands, and the
     caller's job is then given the job as written;
   - when the write is refused, recovery reads the job again. A CANCELLED
     job returns its capacity through the token. A job that is still the
     assignment recovery took is reclaimed from the state just read: the
     same retry count and node, no lease (recovery deleted the
     assignment's lease, so any lease is a new assignment's), and a status
     that moved forward from SCHEDULED to RUNNING to CANCELLING. Anything
     else is left as stored. The status only moves forward, so recovery
     writes at most three times. This finishes a cancel that landed on a
     running job, which nothing else reaches once the lease and the
     worker are gone;
   - a job that went through CANCELLING holds no capacity even with its
     node still set: the outcome that confirmed the cancel credited the
     node, and a reclaim of a CANCELLING job clears it. So
     release_held_capacity returns nothing for such a job (Decision 5);
   - RecoverExpiredLeaseService and RecoverOfflineNodeService take the
     event from the job as written: JobCancelled when it ended CANCELLED;
   - the fence compares lifecycle fields, so a job unscheduled and
     scheduled again on the same node between recovery's read and write
     would look unchanged. Recovery never meets that case: the scheduler
     unschedules only a job it has not handed to a worker, and every
     recovery path reaches a job through a worker's lease or running job,
     which exist only after the job was handed over. A version column
     would close it in storage, as a schema change of its own.
8. The retry, slice 4, in RetryJobService:
   - the retry is applied to a copy and written with a fenced write, so
     nothing changes before the write;
   - only a retry moves a FAILED job, so a refused write means another
     retry handled the same failure first. A retry is a request about the
     failure it saw, so the job is returned as stored and is not retried a
     second time, even if it has since failed again. The route answers 200
     with that job, as it already does for a retry with nothing to do.
9. The outcome, slice 5, in ReportJobOutcomeService and
   WorkerExecutionLoop, through store_outcome:
   - the worker lets go of the job with Worker.finish_job, which does not
     touch the job. The outcome is applied to a copy of the job read
     fresh and written with a fenced write, so a worker's own copy, which
     may carry a cancel request it stamped itself, never decides what is
     written;
   - the job must still have the retry count it ran with. Every new
     assignment after a running job comes through a reclaim or a retry,
     and both move it;
   - ADR 0029's rule is an explicit check: when the write is refused
     because the job moved from RUNNING to CANCELLING, the outcome is
     written once more over the CANCELLING job, which keeps the cancel
     request. Any other change ends it, so there are at most two writes;
   - an outcome the stored job cannot take, such as finishing a job
     recovery failed, is not written. Nothing overwrites a terminal job;
   - the node is credited only after the outcome's write lands, so the
     outcome and recovery never both credit it;
   - an outcome not stored credits nothing and records no event.
     ReportJobOutcomeService answers JobOutcomeNotStoredError, a
     WorkerJobMismatchError, which the outcome routes already answer with
     409. The worker loop logs a warning;
   - the outcome leaves assigned_node_id set on the finished job. The
     capacity token is only consulted for a CANCELLED job, and a job that
     went through CANCELLING returns nothing (Decision 7). Clearing the
     node would change what every reader of a finished job sees, which is
     a domain change of its own.

## Slices

1. The scheduler, schedule and unschedule. Done.
2. The start, in two parts.
   - 2a: the capacity token (Decision 5), used by reclaim_job's
     cancelled branch and by the scheduler for a cancelled job already
     stored on a node. Done.
   - 2b: the fenced start in StartJobService and WorkerExecutionLoop,
     replacing persist_job_started (Decision 6). Done.
3. reclaim_job, used by RecoverExpiredLeaseService,
   RecoverOfflineNodeService and CreateWorkerService (Decision 7). Done.
4. RetryJobService (Decision 8). Done.
5. The outcome writes in ReportJobOutcomeService and
   WorkerExecutionLoop (Decision 9). Done.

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
- Recovery never writes a reclaimed job over a finished, cancelled or
  newly assigned job, two recovery paths reclaim one job once, and a
  cancel that lands while recovery runs ends CANCELLED and is recorded as
  JobCancelled.
- One failure is retried once, however many retries of it race, and a
  late retry never requeues a job that was already scheduled or ran again.
- An outcome never overwrites a terminal or reclaimed job or a later
  assignment, keeps a cancel request that landed during the run, and the
  node is credited once whether the outcome or recovery gets there first.
  Every job write but the creation of a job is fenced.

## Not Claimed

- That a finished job may not overwrite CANCELLING. ADR 0029 allows it on
  purpose, and Decision 9 keeps it as an explicit rule.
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
  tests/application/test_reclaim_is_fenced.py \
  tests/application/test_retry_is_fenced.py \
  tests/application/test_outcome_is_fenced.py \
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

2026-12-28. Slice 3, recovery. Ten tests, each on the in-memory backend
and on Postgres, hook the point just before recovery's job write. The
other writers start from their own earlier read, and the cancel is the
real CancelJobService. Run against an untouched worktree of main they
give 20 failed, each on an assertion of the race it hooks: recovery's
write landed where it must be refused, a retry was consumed, QUEUED
replaced CANCELLED, the node was credited twice, or JobReclaimed was
recorded for a cancel. The first run with the fix gave 4 failed, and both
causes were in my change. Recovery compared the refused job with its own
live copy, which in memory is the stored job the cancel had just changed,
so the forward check saw CANCELLING against CANCELLING; it now compares
with the snapshot it wrote against. And one test unscheduled the job and
scheduled it again on the same node, which leaves every fenced field as
recovery read it, so no conditional write can see it. Production never
does that to a job a worker holds (Decision 7), and the test was replaced
by one that proves the forward rule bounds the loop. With the fix the ten
tests, the guard, the earlier slices' tests and the recovery tests give
120 passed. Ten breaks by hand each fail exactly the expected tests. A
plain save fails nine of the ten tests on both backends. Dropping the
lease, retry or node check, or the forward rule, each fails its own test
on both backends. Giving up after a refusal fails the running cancel, the
scheduled cancel and the event test on both backends. Crediting a job
that went through CANCELLING fails that test on both backends. Taking the
event from CANCELLING fails the event test on both backends. Not handing
the caller the written job fails the running cancel and the event test on
Postgres only, since in memory the caller holds the stored job. Comparing
with the live copy fails those two tests in memory only. The guard list
drops job_execution_support.py. tests/architecture, tests/domain,
tests/application, tests/presentation and tests/scripts give 2579 passed
with the Postgres test database. ruff and mypy are clean.

2026-12-28. Slice 4, the retry. Three tests, each on the in-memory backend
and on Postgres, hook the point just before the retry's write. Run against
an untouched worktree of main they give 5 failed, 1 passed, each failure an
assertion: the late retry wrote QUEUED over a job the other retry had
already scheduled, and over a job that had run and failed again since, and
in memory the retry changed the stored job before its write. The one pass
is that last test on Postgres, which builds a new job on every read, so
the in-place change cannot show there. With the fix the three tests, the
guard and the existing retry test give 8 passed. Three breaks by hand each
fail exactly the expected tests. A plain save fails the first two tests on
both backends. Retrying again after a refusal fails the second test on
both backends. Applying the retry to the job read fails the third test in
memory only. The guard list drops retry_job_service.py and now lists the
creation of a job and the two outcome writes of slice 5.
tests/architecture, tests/domain, tests/application, tests/presentation
and tests/scripts give 2585 passed with the Postgres test database. ruff
and mypy are clean.

2026-12-28. Slice 5, the outcome. Eight tests, each on the in-memory
backend and on Postgres, cover the agent's report through
ReportJobOutcomeService and the worker loop. Run against an untouched
worktree of main they give 15 failed, 1 passed. Fourteen failures are
assertions: the outcome erased a cancel request that landed first, wrote
COMPLETED over a job recovery reclaimed or failed and over a later
assignment, credited the node twice, kept writing over a job that did not
move forward, and in memory showed COMPLETED before its write. The
fifteenth is main crashing with InvalidJobTransition from FAILED to
COMPLETED when the agent reports a job recovery already failed, which
answers 500 in production. The one pass is the in-place test on Postgres,
which reads a fresh job every time. With the fix the new tests, the
guard, and the outcome, worker loop and earlier slices' tests gave 111
passed and 1 failed: test_the_outcome_event_is_written_after_the_outcome_is_saved
recorded only save() calls, and the outcome now writes through
save_if_unchanged. The order it guards, worker, then job, then event, is
unchanged, so the test now records both kinds of job write, with its
assertion as it was, and passes. Eight breaks by hand. Seven fail exactly
the expected tests. A plain save fails the first six tests on both
backends. Giving up after a refusal fails both cancel tests on both
backends. Dropping the retry check fails the later assignment on both
backends. Dropping the forward rule fails the bound test on both
backends. Not catching a transition the stored job cannot take fails the
failed-job test on both backends. The loop recording an event for an
outcome not stored fails its test on both backends. A silent service
fails the four refusal tests on both backends. Applying the outcome to
the stored job in place was expected to fail the in-place test in memory,
and it also fails both cancel tests in memory: the stored job itself
changes before the fenced write compares it, so after the cancel the
outcome refuses its own write and is dropped. That is the correct
outcome, and the expected set was wrong. The guard lists only the
creation of a job. tests/architecture, tests/domain, tests/application,
tests/presentation and tests/scripts give 2601 passed with the Postgres
test database. ruff and mypy are clean.

2027-01-01. Decision 5 stated that a job holds its node's capacity while
assigned_node_id is set. A finished job keeps its node as the record of
where it ran, and the outcome that finished it already returned the
capacity, so the rule is now stated with the statuses it covers, here,
in Job.release_node and in release_held_capacity. No behavior changed.
test_a_finished_job_holds_no_capacity pins the rule on both backends. The
capacity token refuses a completed or failed job with InvalidJobTransition
before any write, and returns nothing for a job cancelled after a request.
A reclaim returns nothing for all three, and each job keeps its status and
its node. Two breaks were run. Letting release_node clear any job failed
exactly the completed and failed cases, with DID NOT RAISE, and removing
the cancel-request check in release_held_capacity failed exactly the
cancelled cases, on both backends.

2027-01-01. The last point of Decision 7 holds that recovery never meets a
job unscheduled and scheduled again on the same node, because every
recovery path reaches a job through a worker's lease or running job. The
orphan sweep of ADR 0131 reaches a SCHEDULED job through neither, so that
premise stopped holding when the sweep landed. A test run against main
showed the sweep unscheduling a job the scheduler had scheduled again
since its first sighting, on both backends. ADR 0132 closes it with the
version column this point foresaw, which every fenced write now compares.
