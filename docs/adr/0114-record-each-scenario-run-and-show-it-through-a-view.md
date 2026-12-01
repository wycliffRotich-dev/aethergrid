# ADR 0114: Record Each Scenario Run and Show It Through a View

## Status

Proposed. This ADR decides how one run of the lease scenario is recorded
and how the public side shows it. Nothing in it is built yet and nothing
is deployed. Each slice that is built adds a dated entry under Progress.

Related: ADR 0054, ADR 0064, ADR 0098, ADR 0099, ADR 0102, ADR 0106, ADR
0107, ADR 0108, ADR 0109, ADR 0113.

## Context

ADR 0113 built the driver of the lease scenario and left one thing for a
later ADR: storing and showing its result (decision 7). Today a run prints
its result to standard output and nothing keeps it.

The times in that result are the driver's own. The driver polls node B
every 5 seconds, so the time it gives for B taking the job can differ from
the rows by up to that interval. In the first real runs it put the moment
at 57.8 seconds into a run, while the rows put it near 53.

The rows already hold the truth. The events of the job say when it was
created, when each lease was acquired and when it completed. The record of
the reclaimed lease (ADR 0107) says when the lease was acquired, when it
was due to expire and when reclaim removed it. The record of the refused
renew (ADR 0108) says when the stale call was refused. One fact is in no
row: the answer the API gave to that call. ADR 0108, decision 6, leaves it
to the driver.

So a run can be recorded from rows plus that one answer. The record must
be something a caller cannot bend. A key that may record runs must not be
able to write a time, an id or a line of text that reaches the public
page. The answer to the stale renew is no exception. The API builds its
text from the id of the worker alone, so the service can build the same
text from a row and compare, and the caller supplies nothing free.

## Decision

1. A scenario run is a domain concept, ScenarioRun, in
   app/domain/entities. It is immutable and written once. It holds an id,
   the tenant, the job id, the id of the lease that reclaim removed, the
   lease length in seconds, eight times, the status and the body of the
   answer to the stale renew, and recorded_at. The eight times are
   job_created_at, lease_acquired_at, last_renewed_at, lease_expires_at,
   reclaimed_at, second_lease_acquired_at, completed_at and refused_at.
2. Every one of those times is taken from a row and never from the caller.
   job_created_at, second_lease_acquired_at and completed_at are the times
   of the JobCreated event, the second LeaseAcquired event and the
   JobCompleted event of the job. lease_acquired_at, lease_expires_at and
   reclaimed_at are read from the record of the reclaimed lease, and
   refused_at from the record of the refused renew. last_renewed_at is
   lease_expires_at minus the lease length, because an acquire and a renew
   both set the expiry to the time of the call plus that length. The lease
   length is DEFAULT_LEASE_DURATION, read from the code. recorded_at is
   the time of the record.
3. A record is refused unless each time is not earlier than the one before
   it in the order of decision 1, and last_renewed_at is later than
   lease_acquired_at. The second condition shows that the first worker
   renewed its lease at least once.
4. ScenarioRunRepository, in app/domain/repositories, has three methods:
   save, get_for_job and list_recent. Each takes the tenant, and a record
   in another tenant answers like a missing one (ADR 0064, point 5). save
   keeps the first record of a job and changes nothing for a second. The
   PostgreSQL implementation and the in-memory one pass one shared
   contract. The sqlite and memory backends use the in-memory one.
5. RecordScenarioRunService, in app/application/services, takes from the
   caller the job id, the lease id, and the status and the body of the
   answer to the stale renew. The tenant comes from the key. The service
   reads, in that tenant, the job, its events, the record of the reclaimed
   lease and the records of refusals of that lease. It records only when
   all of this holds: the job is COMPLETED; the reclaim record names the
   same job and was made by the expired_lease path; a renew refusal with
   the reason no_active_lease exists for the lease; the events hold
   JobCreated, then LeaseAcquired, then one JobReclaimed, then a second
   LeaseAcquired, then JobCompleted, in that order, with other event types
   allowed between them; the status is 409; and the body passes decision
   6. Otherwise it raises ScenarioRunRejected with a reason code and
   records nothing. A missing row and a row of another tenant give the
   same rejection.
6. The body must equal one text and no other: the compact JSON object with
   the single key detail, whose value is the message of NoActiveLeaseError
   for the worker of the refused renew. The worker id is read from the
   refusal record, never from the caller. The service builds the expected
   text from the exception class itself and not from a copy, so the check
   follows the message, and a test calls the renew route with a stale
   lease and requires the answer to equal that text. The status and the
   body are stored as the API sent them, and no text from the caller
   reaches the record.
7. A new scope, runs:record, joins KNOWN_SCOPES. A domain function,
   authorize_run_recording, in app/domain/services beside
   job_authorization, raises ScopeDeniedError without it. POST
   /scenario-runs sits in a new router behind require_api_key and
   require_rate_limit. Its request model refuses extra fields. It answers
   201 with the record for a new one, 200 with the first record for a job
   already recorded, 422 with the reason code of a rejection and no echo
   of the input, and 403 without the scope. The router catches
   ScopeDeniedError and answers the 403, as the jobs router does.
8. The run key of ADR 0113 still holds no scope. A second key of the demo
   tenant holds runs:record and nothing else. The driver gains a record
   command. It reads the saved result of a run and a key file with the
   same rules as the run command, sends only the job id, the lease id and
   the status and body of the last answer, and calls no route for a result
   whose run failed. It sends the key only to a loopback address until a
   deployment ADR names another.
9. Migration 0011 adds the table scenario_runs with the columns of
   decision 1, every one required. A composite key on job_id and tenant_id
   points at the job and one on tenant_id and lease_id points at
   lease_reclaims, both with ON DELETE CASCADE, so the database refuses a
   record whose job or reclaim record is missing or is in another tenant.
   The pair tenant_id and job_id is unique. A check fixes the status at
   409 and the lease length above 0. The migration only adds a table and
   grants nothing.
10. Migration 0012 creates the view public_scenario_runs with every column
    except tenant_id, named one by one, with security_barrier on, running
    with the rights of its owner and joining public_demo_scope on
    tenant_id, as migration 0010 does. It grants nothing. ADR 0098,
    decision 1, and ADR 0099, decision 6, now read eight views.
    scripts/grant_public_read.sql and scripts/create_public_app_role.sql
    name the eight and ask for migrations up to 0012. The role still holds
    no privilege on scenario_runs, and a test says so. The read port gains
    one frozen record with exactly the columns of the view and one method,
    list_scenario_runs, which takes a limit and cuts it to its maximum (ADR
    0102). The public app gains one GET route, /public/scenario-runs,
    behind the same gate, row limit and fixed 503 body, with a response
    model of its own (ADR 0094, decisions 2 and 3).
11. The execution log panel of ADR 0106, item 6, is built from the times
    of the record, with fixed wording kept in the frontend, and the driver
    writes no lines. The line that the mockup calls heartbeat lost reads
    last renew seen and shows last_renewed_at with the lease length beside
    it. The refusal line shows the stored answer, which equals the text of
    decision 6. Nothing a caller writes reaches the page.

## Consequences

- Every line of a run on the page is a time from a row, so each can be
  checked against /public/events, /public/lease-reclaims and
  /public/lease-refusals for the same job.
- A key with runs:record can record only a run whose rows exist in its own
  tenant. It cannot write a time, an id or a line of text.
- The run key keeps no scope. The new key can do one thing.
- A job that is deleted takes its record with it.
- The cost is one scope, one key, one route, two migrations, one view and
  one public route.

## Alternatives Considered

- **Take the times from the driver steps.** Rejected. They lag the rows by
  up to the polling interval, and a caller could write any value.
- **Let the driver write to the database.** Rejected. It would need
  database credentials and would skip the key and the tenant rule of ADR
  0113, decision 1.
- **Store the whole result the driver returns.** Rejected. It is text from
  the caller, and part of it would reach a public page.
- **Fixed lines written by the driver for the execution log.** Rejected.
  Every line of the log is a time that a row already holds, so the log is
  built from the record and the driver writes none (decision 11 replaces
  ADR 0106, item 6).
- **A view that joins events, reclaims and refusals at read time.**
  Rejected. It has no place for the captured answer, cannot tell which job
  is a run, and would repeat the join on every public read.
- **Give the run key the new scope.** Rejected. ADR 0113, decision 1, says
  the run key holds no scope.

Not claimed: safe to expose.

## Progress

2026-12-01. Written before any code. The first slice is the entity, the
port, the two implementations with their shared contract and migration
0011, tests first.

Not claimed: safe to expose.
