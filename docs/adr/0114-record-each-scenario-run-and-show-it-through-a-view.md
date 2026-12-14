# ADR 0114: Record Each Scenario Run and Show It Through a View

## Status

Accepted. This ADR decides how one run of the lease scenario is recorded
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

2026-12-01. Slice 1: the storage for the record of a run is built. The
service, the route and the public view are later slices, and nothing of
the record is wired into the application yet.

What is built: the entity ScenarioRun, the exception InvalidScenarioRun,
the port ScenarioRunRepository, the in-memory and PostgreSQL repositories
and migration 0011. ScenarioRun is frozen. It refuses a time without a
zone, a status other than 409, a lease length of 0 or less, a
last_renewed_at that is not exactly lease_expires_at minus the lease
length, a last_renewed_at that is not later than lease_acquired_at, and
any time earlier than the one before it in the order of decision 1, with
recorded_at last. Equal neighbouring times are accepted. The port keeps
the first record of a job and raises nothing on a second. list_recent
returns the newest recorded_at first, then the id ascending, and an empty
list for a limit below 1. The PostgreSQL repository saves with ON CONFLICT
on the tenant and the job id and does nothing. The checksum of 0011 is in
the frozen list, and the repository rule test of ADR 0064, point 4, lists
the new port and the new entity.

Migration 0011 creates scenario_runs with the columns of decision 1. The
names chosen for three of them are lease_length_seconds,
stale_renew_status and stale_renew_body. A check fixes the status at 409
and a check fixes the lease length above 0. The pair tenant_id and job_id
is unique. A key on job_id and tenant_id points at jobs, and a key on
tenant_id, lease_id and job_id points at lease_reclaims, both with ON
DELETE CASCADE. The database therefore refuses a record whose job or
reclaim record is missing or is in another tenant, and a record whose
reclaim record belongs to another job. The public read role has no
privilege on the table.

Decision 9 is corrected. It says that the migration only adds a table and
that the key to lease_reclaims names the tenant and the lease. Migration
0011 also adds a unique index on lease_reclaims over tenant_id, lease_id
and job_id, and the key of scenario_runs names all three. The index holds
for every row that exists, because tenant_id and lease_id are already
unique there, so an older image keeps working after a rollback (ADR 0071,
decision 7). The sentence in Status that nothing is built yet is out of
date from this entry on.

New tests, 107: entity 44, in-memory contract 13, PostgreSQL contract 21,
migration 29. One shared contract runs against both repositories.
PostgreSQL adds 8 tests of its own: a job that is missing, a reclaim
record that is missing, a reclaim record of another tenant, a job of
another tenant, a reclaim record of another job, deletion with the job,
deletion with the reclaim record, and two saves for one job at once, which
keep exactly one record. The migration tests run on a scratch schema built
from the real migration files. They check that 0011 is the next after 0010
and that the reclaim records which exist before it are kept, the columns,
the primary key, the two foreign keys, the unique key, the unique index on
lease_reclaims, each refusal named above, the check on the status, the
check on the length and that the public read role holds none of the seven
privileges. The frozen list gained the line of 0011.

Flaws found and fixed. A review of the plan for the migration found that
the key to lease_reclaims named the tenant and the lease and not the job,
so a record could name one job and the reclaim record of another job in
the same tenant. The unique index and the key on three columns close this
in the database, and a test in the migration file fails without the key on
three columns. A review of the tests before the breaks found six gaps, and
a test was added for each: the limit below one saved a single record, so
the in-memory repository passed without its guard and the test saves two
records now; a lease length of one second; a zone that gives no offset; a
time in another zone; an answer with quotes, a backslash, a new line and
non-ASCII text, kept exactly; and two saves for one job at once.

What each deliberate break turned red, in the real tests. 51 breaks in
all.

Entity, 23 breaks. The check for a missing offset dropped (8 tests). The
whole zone check dropped (16). A lease length of 0 accepted (1). A lease
length of 1 refused (1). A status refused only below 409 (2). A status
refused only above 409 (2). The last renew refused only when it is below
the expiry minus the length (1), and only when it is above (1). A last
renew equal to the acquire accepted (1). Equal neighbouring times refused
(6). The order check skipped for reclaimed_at (1),
second_lease_acquired_at (1), completed_at (1), refused_at (1),
recorded_at (1) and lease_acquired_at (1). The zone check skipped for
job_created_at (2), lease_acquired_at (2), reclaimed_at (2),
second_lease_acquired_at (2), completed_at (2), refused_at (2) and
recorded_at (2).

In-memory repository, 9 breaks. The key with its two parts swapped (4).
The read ignores the tenant (1). setdefault replaced by assignment (1).
The list ignores the tenant (1). The id sort dropped (1), the id sort
reversed (1). recorded_at ascending (3). The limit plus one (1). The limit
guard dropped (1).

PostgreSQL repository, 10 breaks. ON CONFLICT dropped (2). ON CONFLICT on
the id (2). The read ignores the tenant (1). The list ignores the tenant
(1). recorded_at ascending (3). The id descending (1). The limit plus one
(1). The limit guard dropped (1). lease_acquired_at written from
job_created_at (9). The answer always written as one fixed text (10).

Migration 0011, 9 breaks. The status check accepts 409 and above (2). The
length check accepts 0 (1). The unique key dropped (2). The job key
dropped (1). The reclaim key dropped (5). The reclaim key without its
cascade (1). The primary key dropped (1). stale_renew_body made nullable
(1). SELECT granted to the public read role (1).

No break survived.

Not claimed: safe to expose.

2026-12-04. Slice 2: the scope runs:record and the check that needs it.
The service, the route, the key, the driver command and the public view
are later slices, and nothing of this is wired into the application yet.

What is built: RUNS_RECORD, a third member of KNOWN_SCOPES, and
authorize_run_recording in app/domain/services/run_authorization.py. The
function is pure and has the shape of authorize_job_creation: it takes
the scopes a caller holds and raises ScopeDeniedError naming runs:record
when it is missing. No other scope implies it, and a key may hold other
scopes beside it. validate_scopes needed no change, so a key can now be
issued with the scope.

New tests, 9: seven cases in a truth table (no scope, runs:record,
jobs:execute alone, keys:manage alone, both of those together, an
unrelated runs scope, and runs:record beside another scope) and two in
tests/domain/test_api_key_scope.py (the scope is in the vocabulary, and
validate_scopes accepts it). Each test was seen to fail before the code
existed, on the missing module and the missing name.

What each deliberate break turned red, in the real tests. 6 breaks in
all. The condition inverted (7). The check never raising (5). The check
always raising (2). The wrong scope named in the error (5).
jobs:execute accepted as enough (2). Any non-empty set of scopes
accepted (4).

No break survived.

Not claimed: safe to expose.

2026-12-04. Slice 3 decisions: the rules of decisions 5 and 6 are made
exact before the service is written. Nothing is built by this entry.

Read before writing. The three event repositories do not order alike.
The in-memory one returns insertion order, SQLite orders by rowid and
PostgreSQL orders by occurred_at with no second key. None of them
filters on aggregate_type. The port promises no order and an event has
no sequence number, so the service sorts the events of the job by
occurred_at itself and does not rely on the order it is given.

What the service checks, in addition to decisions 5 and 6.

1. The worker. The refusal must name the worker of the reclaimed lease
   (refusal.worker_id equals reclaim.worker_id). Without this, a key
   in the tenant could call renew for an idle worker with the lease id
   of another worker and write a real refusal for that lease. A test
   gives the two different workers.
2. The events. Only events with aggregate_type "Job" and the job id as
   aggregate_id count. The names are the strings the code writes:
   JobCreated, LeaseAcquired, JobReclaimed and JobCompleted. The job
   must have exactly one JobCreated, two LeaseAcquired, one JobReclaimed
   and one JobCompleted. After sorting by occurred_at the order must be
   JobCreated, LeaseAcquired, JobReclaimed, LeaseAcquired, JobCompleted.
   Events of other types may lie between them. If two of these five
   events have the same time, the order cannot be proven and the run is
   rejected.
3. The refusal. It must be a renew with the reason no_active_lease. The
   repository keeps the first refusal of a lease for each operation and
   reason, so a different worker that refused first leaves no refusal
   for the right worker, and the run is rejected. A failed save of the
   refusal leaves no row, and the run is rejected too.
4. The body. Only the text built from NoActiveLeaseError and the worker
   of the refusal is accepted. A body that holds the message of
   LeaseNotFoundError is rejected, and has its own test. Both errors
   answer 409 through the same route, so the status alone cannot tell
   them apart.
5. The times. The entity already refuses a refused_at earlier than
   completed_at, so the stale renew must be made after the job
   completed. It also refuses a lease that was never renewed, because
   last_renewed_at would equal lease_acquired_at. The service catches
   InvalidScenarioRun and raises ScenarioRunRejected, so the route
   answers 422 and not 500.
6. The lease length. The rows do not hold it. It is DEFAULT_LEASE_DURATION
   from the code at the time of recording, so a run must be recorded
   under the same code that ran it. A test pins the value at 30 seconds
   and its failure message names this ADR.
7. The refusal time. A second refusal of the same kind is not saved, so
   refused_at can be earlier than the answer the driver saw if the stale
   worker retried. The two answers are identical. The stored time is
   still the time of a true refusal of the same kind.
8. The id and the time of the record. The service uses uuid4 and
   utc_now from app.domain.entities.lease, as LeaseRefusal.record does.
   There is no clock to inject.
9. The rejection. ScenarioRunRejected is a DomainError with a reason
   code. A missing row and a row of another tenant give the same
   rejection, and nothing is recorded. The job is read with
   get_by_id for the tenant and never across tenants.
10. A second call for a job that has a record returns that record and
    writes nothing.

Not claimed: safe to expose.

2026-12-04. Correction and two rules for the events. Three statements of
the entry above are out of date and are left as written. Two rules come
from reading the code that writes the events.

Corrected. Item 3 of the entry above says that a refusal saved first by
another worker leaves no refusal for the right worker and that the run is
then rejected. That gap is closed in the code and not left as a
rejection: ADR 0108 now saves a refusal only for the worker of the
reclaim record, keeps the latest refusal of each kind and has a key in
the database for the worker (migration 0012). Item 7 is out of date in
the same way: refused_at is the time of the latest refusal of its kind
that was saved before the run was recorded. The check on the worker of
the refusal stays in the service, because rows written before migration
0012 are not checked by the key. Any line of this ADR that names
migration 0012 for the public view is out of date, and that migration is
0013.

The events. The events of a job are written in one place,
RecordJobEventsService, and every event type that the application writes
is a fixed string chosen in code. No field of a request becomes an event
type. The service adds two checks that tie the events to the reclaim
record, with no tolerance in either.
1. The JobReclaimed event is not earlier than reclaimed_at of the
   reclaim record. The recovery path makes the reclaim record first and
   the event after it, and each time is read from the clock when it is
   made, so the two can be equal and cannot be in the other order.
2. The first LeaseAcquired event is not earlier than lease_acquired_at
   of the reclaim record. The lease is created and saved before its event
   is made. The rows cannot prove an upper bound, so none is checked.
Each check has its own reason code and its own test. An event holds no
lease id, so these two checks and the order of decision 5 are all that
tie the events to the reclaimed lease. The events themselves are tied to
the job.

What a record shows. JobCompleted is written when a worker reports its
outcome, through the worker loop or through the outcome report. A record
therefore shows that the history kept by the control plane follows the
lease scenario, with ownership fenced by the lease id. It does not show
that a process ran, and the text of the public view must not say that it
does.

Not claimed: safe to expose.

2026-12-05. Slice 3: RecordScenarioRunService. The route, the key, the
driver command and the public view are later slices, and nothing of this
is wired into the application yet.

What is built. The service in app/application/services takes the tenant of
the key, the job, the lease and the status and body of the answer to the
stale renew, all by keyword, and nothing else. It reads the job in that
tenant, the reclaim record of the lease, the refusals of the lease and the
events of the job, and records only when every rule of decision 5 and of
the entries of 2026-12-04 holds. Otherwise it raises ScenarioRunRejected
with the reason code of the first rule that failed and records nothing.
The reasons are in ScenarioRunRejectionReason: not_found,
job_not_completed, no_reclaim, reclaim_wrong_job, reclaim_wrong_path,
no_refusal, refusal_wrong_worker, refusal_wrong_job, events_wrong_count,
events_tied, events_out_of_order, reclaimed_event_too_early,
acquired_event_too_early, status_not_409, body_mismatch and
times_inconsistent. The message of the exception holds the code and
nothing a caller sent. A missing job and a job of another tenant give the
same rejection and the same message. A failed read is raised and nothing is
recorded.

The order of the checks is fixed: the job, the reclaim record, the refusal,
the counts of the named events, a tie between two of them, their order, the
two times against the reclaim record, the status, the body and then the
entity. The service sorts the events by occurred_at itself and checks a tie
before the order, so the reason does not depend on how a repository
returned the rows. An InvalidScenarioRun from the entity becomes
times_inconsistent, so the route will answer 422 and not 500.

A second call for a job that has a record is checked like the first one and
then returns the record that is kept. This refines item 10 of the entry of
2026-12-04, which said that a second call returns the first record and
writes nothing: with no check, any key of the tenant could read a record
back with a wrong lease, status or body. The repository still keeps the
first record.

expected_stale_renew_body is a public function in the same module. It
builds the compact JSON text from NoActiveLeaseError and the worker of the
refusal, so the route test and the driver of a later slice use the text
that the service checks and not a copy. The tests of the service write the
text out by hand, so a mistake in the function cannot pass them. A test
calls the real renew route with a stale lease and requires the text of the
answer, byte for byte, to equal both the hand written text and the
function. It passed against the real route, so the answer of the API is
the compact form that the service accepts. The pin of
DEFAULT_LEASE_DURATION at 30 seconds is a test whose failure message names
this ADR. The length is taken from the code at the time of recording, so a
run must be recorded under the same code that ran it.

New tests, 112: service 90, domain 18 (the reasons and the exception), body
3. One test was added to tests/presentation/test_lease_refusal_api.py for
the bytes of the real route. The service tests are a truth table with one
case for each rule, and cases that must still record: other event types
between the named ones, named types of another aggregate type, events saved
in reverse order, the same events of another job or tenant, and times equal
to the reclaim record.

Flaws found and fixed. The first file of the service was written with a
tangled count check and a placeholder for the order, and it was replaced
before any test ran on it, so the record of the red run is the missing
module and not the service. A first mutation run left six breaks alive.
Four were the tenant and id filters of the reclaim, refusal and event
reads, which a correct repository makes dead, and tests with repositories
that ignore their filters now kill them. Two stay alive as equivalent
mutants. A worker id is plain ASCII, so ensure_ascii cannot change the
text. The body is built from the worker of the refusal, and the service has
already refused a refusal whose worker differs from the reclaim record, so
the two are equal at that line.

What each deliberate break turned red, in the real tests. 41 breaks in all,
39 red and 2 equivalent. The job read without the tenant (4). Any status
accepted (7). The reclaim tenant check (1), job check (1) and path check
dropped (2) and inverted (73). The refusal operation filter (1), reason
filter (1), tenant filter (2), worker check (1) and job check (1) dropped.
The aggregate type filter (3), aggregate id filter (1) and tenant filter
(1) of the events dropped. The sort dropped (7). The tie check dropped (8).
The order check dropped (6). The count check dropped (13), and each of the
four counts loosened (49 each). The reclaimed event bound dropped (1) and
made strict (1). The acquired event bound dropped (1) and made strict (1).
The status check dropped (6). The body check dropped (8). The body built
with a space (23) and with another key (22). InvalidScenarioRun not caught
(3). The save dropped (10). The kept record not returned (1). A lease
length of 31 seconds (16). last_renewed_at taken from the acquire (16).
job_created_at taken from the first acquire (15). completed_at taken from
the second acquire (5). The second acquire taken from the first (16).
refused_at taken from the completion (3).

No break survived except the two equivalent ones named above.

Not claimed: safe to expose.

2026-12-05. Slice 4 decisions: the route and its wiring are made exact
before any code is written. Nothing is built by this entry.

The split. Slice 4 is the result of the service, the wiring and POST
/scenario-runs. The second key and the record command of the driver
(decision 8) move to slice 5. The route and the wiring change what the
application serves. The key and the command change what an operator
handles: a key file and the loopback rule. Each gets its own review. The
public view stays in slice 6 and the log panel in slice 7.

Read before writing. The routers take require_api_key and
require_rate_limit as dependencies, and create_job is the pattern for the
scope check. The limit counts a call before the handler runs, so a
rejected call is counted too. The application has no handler for
RequestValidationError, so the answer that FastAPI gives to a request
that the model refuses is its own, and the first test shows what it holds
before the route is written. dependencies.py wires nothing about scenario
runs yet, and api.py includes six routers, each by one call.

The rules of slice 4.
1. The result. The service returns a small frozen result, run and
   created. created is true exactly when the id of the kept record is the
   id that this call built. Reading the repository first would race. A
   test makes two calls at once and requires one record and one call that
   reports created. The tests of the service keep calling record by
   keyword, and a new test pins the return type.
2. The status codes. 201 for a new record. 200 for a repeat that passes
   every rule. 422 with the reason code for a rejection. 403 without
   runs:record. 401 and 429 come from the dependencies that already
   exist. The checks come in this order: key, limit, scope, request,
   rules.
3. The request. It accepts exactly job_id, lease_id, stale_renew_status
   and stale_renew_body, refuses any other field, and takes no value of
   another type: a status sent as the text "409" is refused and not
   turned into a number. stale_renew_body has a max_length just above the
   real text. A test measures that text from expected_stale_renew_body
   and the limit is set from it, so the number is not chosen by hand.
4. The 422. It holds only a fixed code, for a rejection and for a request
   that the model refuses alike, and never the message or the value of
   anything the caller sent. The route checks the scope before it reads
   the body, so a key without runs:record gets the 403 for any body and
   learns nothing about the model.
5. The canary. A test puts a canary string in every input field of a
   rejected call, of a refused request and of a denied scope, and
   requires that it appears in no response body and no log line.
6. The wiring. The repository of scenario runs is the Postgres class over
   the pool if the pool exists and the in-memory class otherwise, built as
   the refusal repository is. The service is built from the same
   module-level repositories as the recorders and the recovery services,
   by get_record_scenario_run_service(). One test against Postgres proves
   the wiring over one pool.
7. The denied scope. It is logged at warning level with the id of the key
   and the missing scope, as create_job does, and the log line holds
   nothing else from the request.
8. The router. It is a new file, included in api.py after api_keys_router
   in the style of the six calls that are there.
9. The other backends. SQLite and memory cannot share lease state with a
   worker agent, so on them the route answers 422 no_reclaim. That is
   correct, and a test states it.

Corrected. Decision 7 says that a job already recorded gets 200 with the
first record. That is out of date. Since slice 3 the service checks a
repeat like the first call, so a repeat gets 200 only when it passes
every rule, and a repeat with a wrong lease, status or body gets 422. The
line of decision 7 is left as written.

Corrected. The entry of 2026-12-05 for slice 3 says "New tests, 112:
service 90, domain 18 (the reasons and the exception), body 3" and then
that one test was added to test_lease_refusal_api.py. The three numbers
add to 111, which are the tests in new files, and the route test is the
112th. The total of 112 was right. The list did not show the route test,
so the lines read as 113, and the PR and commit text of #589 use the same
words. Those lines are left as written.

Not claimed: safe to expose.

2026-12-06. Slice 4: the result of the service, POST /scenario-runs and
its wiring. The second key, the record command of the driver, the public
view and the log panel are later slices. Two lines of the entry
of 2026-12-05 are corrected below and left as written.

What is built. record in RecordScenarioRunService returns a frozen
ScenarioRunRecording with run and created. created is true exactly when
the id of the kept record is the id that this call built, and it is
worked out after the save, so of two calls at once only one reports it.
The router in app/presentation/routers/scenario_runs.py answers 201 for
a new record, 200 for a repeat that passes every rule, 422 with the
reason code for a rejection and 403 without runs:record. The 401 and the
429 come from the dependencies that every router has. The answer holds
every field of the record except tenant_id, with the ids as text, and
only the status code says whether this call created it. The tenant is
the tenant of the key. dependencies.py builds the repository of runs as
the refusal repository is built, and get_record_scenario_run_service
builds the service from the same module level repositories as the
recorders. api.py includes the router after api_keys_router. The
tenancy registry has one more entry. No migration is added.

The order of the checks. FastAPI 0.162.0 was run with a declared body
and a dependency that raises 401. A body that is not JSON answered 422
although the dependency raises 401, and a well formed body of the wrong
type answered 401. So a handler that declares its body cannot keep the
order of 2026-12-05 (key, limit, scope, request, rules) for a caller
with no key, and a route class that rewrites the error of the model
cannot either. The handler takes no body parameter. A dependency reads
the body, and it depends on the scope check, so it runs after the key,
the limit and the scope. It reads the stream in pieces, refuses at once
a body that passes MAX_REQUEST_BYTES, checks the text with
model_validate_json and drops the error of the model, because that
error holds what the caller sent. Every refusal of the request answers
the same 422 with the detail invalid_request. That code belongs to the
presentation layer and is not a member of ScenarioRunRejectionReason.
A client that leaves before the body is whole gets the same refusal.

The request. RecordScenarioRunRequest has four fields, job_id, lease_id,
stale_renew_status and stale_renew_body. It refuses any other field and
is strict, so the text "409" is not read as the number 409. The text of
the body may hold 96 characters, and a test requires that limit to lie
between the real length of the answer, taken from
expected_stale_renew_body, and 16 above it. The request may hold 1664
bytes: 12 for each character of the longest text, because a character
outside the basic plane is two escapes of six bytes, and 512 for the
rest. The longest valid request was measured at 1298 bytes. A test
builds it and requires the cap to lie between that size and 512 above
it, so the cap cannot grow while every test passes.

The denied scope is logged at warning level with the id of the key and
the missing scope, as create_job does, and the line holds nothing else.
A test puts a canary string in every field of a rejected call, of a
refused request and of a denied scope, and in a malformed body, and
requires it in no answer and no log line. One more test makes the job
repository fail and asks the same of the answer and of what is stored.
ErrorTrackingService logs the traceback of an unhandled error and keeps
its message, and nothing in app reads what it keeps.

Corrected. Item 9 of the entry of 2026-12-05 says that on SQLite and
memory the route answers 422 no_reclaim because they cannot share lease
state with a worker agent. What was run: on PostgreSQL and on memory, in
one process, a whole run of the scenario driver through the real routes
was recorded with 201, and the repeat answered 200. On both, a completed
job with no reclaim record answers 422 no_reclaim. SQLite was not run.
No test under tests/presentation can start on it, because the reset
fixture calls clear on the job repository and SqliteJobRepository has
none, and CI runs PostgreSQL only. That gap is older than this slice and
is left for its own change, because every route test shares the fixture.
Whether a run driven by a separate agent process finds its records on
those backends is not shown here. The line of item 9 stays as written.

Corrected. Item 3 of the entry of 2026-12-05 says that the limit on
stale_renew_body is set from the text that a test measures, so the
number is not chosen by hand. It is chosen by hand:
MAX_STALE_RENEW_BODY_LENGTH is the number 96. A test measures the real
text with expected_stale_renew_body and requires the limit to lie
between its length and 16 above it, so the number cannot drift far
from the text, but it is not computed from it. The line of item 3
stays as written.

Flaws found and fixed. The first whole run answered 422
times_inconsistent. The test harness moves leases, nodes and workers
back by each wait but left the events and the reclaim records, so
lease_acquired_at came 49.861 seconds before job_created_at, and the
entity refuses a time earlier than the one before it. The route and the
service were right. World(shift_history=True) now moves events and
reclaim records by the same seconds. Only this test sets it, and the 23
older scenario tests pass unchanged. The same test built the job id from
a string, so the in-memory repository found no row. A JobId holds a UUID,
and the test was fixed. The first race test let the break that works out
created before the save pass. The barrier now waits after the read, and
that break turns one test red. A test that looked for the service getter
in app.routes found nothing, because included routers are not top level
routes. It was removed, and the break that builds the service inside the
handler turns 24 tests red. Two more breaks stayed alive in a first run
of the mutations: a byte cap raised, which a test built from the cap
itself could not see, and a status passed on as 409. The pin on the cap
and a test that sends status 200 and requires the service to receive it
kill them. A client that leaves while the body is read raised
ClientDisconnect out of the dependency and nothing caught it, so a key
holder could end a call with an unhandled error and a logged traceback.
A test was written first and failed on that exception in both of its
cases, and the read now answers the fixed 422. The mutation run then
showed that the test of a body sent from a generator did not prove that
pieces are joined: the break that keeps only the first piece passed all
111 tests. The 30 tests that the break of the last piece turned red
died because stream() ends with an empty piece, which empties the
buffer, so they said nothing about joining. The pieces, the cap and the
leaving client are now tested in test_scenario_run_body_reading.py,
which gives the dependency a fixed list of messages, and the route test
is renamed for what it proves.

Red before the code. The four tests of the service result were written
before the change and failed as they should: three on a missing created
and one on the field list of the result. The tests of the request and of
the route have no record of a red run before the code, so their proof is
the mutation run below. The first version of the disconnect test was
run before the fix and failed in both cases on ClientDisconnect. The file
that replaced it was not run before the fix, and its proof is the
mutation run below.

What each deliberate break turned red, in the real tests. 35 breaks in
all, 33 red and 2 equivalent. Service, 97 tests: created always true
(2), always false (3), worked out before the save (1), the new run
returned and not the kept one (3). Router, 109 tests: the scope check
dropped (8), the 403 not raised (7), 201 and 200 swapped (7), the error
of the model echoed (16), the byte cap dropped (1), the message in place
of the reason code (20), the tenant taken from the lease id (4), the
denied scope logged at debug level (1), the service built inside the
handler (24), the fixed code renamed (18), the rate limit dropped (3), a
rejection not caught (20), a rejection answered with 400 (20), the body
text left out of the answer (1), the message in the log of a denied
scope (1), the job id taken from the lease id (4), the lease id taken
from the job id (2), the status passed on as 409 (1), the body passed on
empty (3), only the last piece of the body kept (30), the body not tied
to the scope with the parameters swapped (4). Schema: extra fields
allowed (6), strict mode dropped (6), max_length dropped (2), the text
limit raised to 960 (1), the byte cap lowered (2), raised by 512 (1) and
by 512000 (1), the job id typed as text (5).

Two stay alive as equivalent mutants. The scope check runs before the
body is read for two reasons: the dependency of the body is tied to the
scope check, and the scope parameter comes first in the handler.
Dropping either one leaves all 109 tests passing, and dropping both
turns 4 red. Neither is removed.

A second run of breaks was made after the disconnect fix and the new
tests, over 115 tests: body reading 6, route 53, request 37, canary 7,
tenant 2, wiring 4, registry 4 and key sweep 2. It breaks the loop that
reads the body. 8 breaks, all red, and one of them is the break of the
last piece from the first run. The disconnect handler re-raising (3),
the disconnect handler doing nothing (1), only the first piece kept (2),
only the last piece kept (32), the cap checked after the loop (2), the
cap tested on one piece and not on the sum (1), the cap made inclusive
(1) and the refusal at the cap dropped (3). Together with the first run
that is 42 distinct breaks, 40 red and 2 equivalent. Every file was
restored byte for byte.

New tests, 113: service 4, request 37, route 53, tenant 2, canary 7,
wiring 4 and body reading 6. The registry and the key sweep gain no
case. Their 6 tests pass with the new route.

Not claimed: safe to expose.

2026-12-06. The tests of tests/presentation run on SQLite, and the one
connection that the sqlite backend shares between its repositories is
made safe for threads. The entry of slice 4 is corrected below and left
as written.

Corrected. The entry of slice 4 says that SQLite was not run, that no
test under tests/presentation can start on it, and that this is left for
its own change. It was run here and the gap is closed. The reset fixture
called clear on SqliteJobRepository, which has none, so every test under
tests/presentation errored in setup, 53 of 53 in the route test file of
slice 4. Whether a run driven by a separate agent process finds its
records on SQLite or memory is still not shown. The lines of the entry
of slice 4 stay as written.

What was run. tests/presentation on SQLite: 750 passed in 2 minutes 53
seconds. On memory: 750 passed in 21.70 seconds. On PostgreSQL with
tests/architecture and tests/support: 823 passed in 1 minute 16 seconds.
On PostgreSQL, tests/application, tests/scripts, tests/architecture and
tests/support: 1179 passed in 44.14 seconds. The 70 tests of
tests/infrastructure/repositories/test_sqlite_*.py pass. CI runs
PostgreSQL only.

Running tests on SQLite. Set NEUROMESH_STORAGE_BACKEND=sqlite and set
NEUROMESH_DB_PATH to a file whose name ends in _test.db. The reset
deletes every row of the jobs, nodes and events tables.
NEUROMESH_DB_PATH defaults to neuromesh.db and is /data/neuromesh.db in
the image, so tests/conftest.py refuses any other path before the
application is imported, as it refuses a PostgreSQL database whose name
does not end in _test. The guard is require_sqlite_test_database in
tests/support/sqlite_test_database.py. It also accepts :memory:, and no
run was made on it.

Flaws found and fixed. The flaky test
test_a_long_running_job_does_not_block_other_requests failed on SQLite
from time to time, and the traceback of one failure showed
sqlite3.InterfaceError raised in SqliteJobRepository.get_by_id on a
thread of the request pool. The sqlite backend builds the job, node and
event repositories over one sqlite3 connection opened with
check_same_thread=False. Since ADR 0032 the cluster tick runs on a
worker thread while requests run on the event loop and its thread pool,
so the connection is used from several threads at once. The docstring of
create_connection left it to the callers to serialize their use, and
none did.

Measured with the Python 3.12.3 and SQLite 3.45.1 of this run. Eight
threads running one SELECT 3000 times each on one shared connection,
with no repository code, raised errors in 5 of 5 attempts, 810 to 2973
of them bad parameter or other API misuse in 24000 calls, and in 1
attempt a decode error on text that was not there.

The new test_sqlite_shared_connection_threads.py runs 8 threads for 120
rounds over the three repositories on one connection. It was red in 5 of
5 runs before the fix. It showed misuse, a broken transaction state
(cannot start a transaction within a transaction, and cannot commit
because no transaction is active), rows read back with empty columns,
saved rows not found, events lost or duplicated, a lookup by id that
returned a different row than the one asked for, a UNIQUE failure on a
new event id in 2 of 5 runs, and a tenant conflict refused for a job or
a node that had just been created, because save judges a conflict from
the row count of its statement. Every failure began in a repository
method and none in the test. All rows in the test belong to one tenant,
so whether a row of another tenant could be returned was not tested.

Fixed. create_connection in
app/infrastructure/repositories/sqlite_connection.py returns
SerializedConnection, which holds one lock. execute takes it, reads
every row, copies the row count and closes its cursor before it lets go,
so no cursor outlives the call that made it. commit and close take it
too. The repositories keep their code and take the new type. After the
fix the new test passed 10 of 10 runs and the flaky test passed 10 of 10
on SQLite. For a race that is evidence and not proof, so the proof is
the breaks below. The Dockerfile sets the sqlite backend and
docker-compose.yml sets postgres. PostgreSQL goes through the connection
pool and shares no connection, and the flaky test was green on it in
every run.

The harness gap. age_history in tests/support/lease_scenario.py, written
in slice 4, had a PostgreSQL branch and a memory branch and asserted
that the events were in memory, so the whole scenario test of the wiring
file failed on SQLite in 3 of 3 runs. It has a SQLite branch now. It
reads each stored time, shifts it as a datetime and writes it back in
the same text form, on the connection of the event repository. The test
passes on SQLite in 3 of 3 runs, and on memory and PostgreSQL.

Leaks found by the new reset tests. The reset of the memory backend
never emptied the events. The reset of memory and SQLite never emptied
the leases, the reclaim records, the refusal records and the scenario
runs, which PostgreSQL empties through foreign keys that cascade from
jobs, nodes and workers. A test for each was written first. The test of
the events was red on memory, and the test of the four lease stores was
red on memory and SQLite. Both were green on PostgreSQL, and every store
held a row before the reset. They pass on all three backends now, and no
other test depended on the leftovers: tests/presentation passes on all
three. The reset is one function, empty_repositories in
tests/support/repository_reset.py, which the fixture calls before and
after each test.

What each deliberate break turned red. 46 breaks in all, 44 red and 2
equivalent, every file restored byte for byte. Guard, 9 of 9: the call
dropped, the default path changed, the backend test never true, any path
accepted, a name that only contains _test.db accepted, the bare name
accepted, :memory: refused, the suffix shortened, no error raised.
Reset, 19 of 21: each of the three DELETEs on SQLite, the commit, the
worker clear, the branch never taken, the clears of jobs, nodes, workers
and events on memory, the events, jobs and nodes deletes on PostgreSQL,
each of the four lease stores, the branch that empties them and its
clear. The SQLite branch never taken died as setup errors and not as
failed tests, because the fixture then calls clear on a class that has
none. age_history, 5 of 5: shift not applied, wrong sign, commit
dropped, events not shifted, only the first shifted.
SerializedConnection, 11 of 11: the lock removed from execute, from
commit and from close, the read of rows moved out of the lock, the
cursor not closed, the row count always 0, and five faults in the
reading of rows.

The first run left 11 real gaps alive: the commit of the reset and of
age_history, a partial shift, no lock on commit and on close, which
three retries of the thread test did not hit, the cursor close, and five
members of the reading of rows. They were killed by tests written after
it. sqlite_committed.py reads through a second connection, which sees
only committed rows. test_age_history.py shifts three events.
test_sqlite_serialized_connection.py checks the lock without threads,
with a stand-in connection that records whether the lock is held at each
call.

Two stay alive as equivalent mutants. The deletes of leases and of
workers in the PostgreSQL statement of the reset change nothing, because
leases.job_id, leases.worker_id and workers.node_id are ON DELETE
CASCADE (migrations 0001 and 0004) and the deletes of jobs and nodes
carry them. Both survived with a lease row present. They are left in the
statement.

New tests, 30: guard 13, serialized connection 13, shared connection
threads 1, reset 1, lease state 1 and age_history 1.

Not claimed: that CI runs SQLite, which it does not, or that SQLite is
fit for concurrent load.

2026-12-07. CI runs the SQLite backend tests since #593, which was
merged the day before. The entry of slice 4 and the SQLite entry are
corrected below and left as written.

Corrected. The entry of slice 4 and the SQLite entry say twice that CI
runs PostgreSQL only, and the last line of the SQLite entry says that CI
does not run SQLite. That held until #593. The test job of ci.yml still
runs the suite against PostgreSQL, and a second job, test-sqlite, runs
on SQLite. The lines stay as written.

What the lane runs. test-sqlite in .github/workflows/ci.yml runs on
Python 3.11 and 3.12 with NEUROMESH_STORAGE_BACKEND=sqlite and
NEUROMESH_DB_PATH=:memory:, which the guard of tests/conftest.py
accepts. It runs pytest on tests/presentation, tests/architecture,
tests/support and tests/infrastructure/repositories, and leaves out
every file with postgres in its name. The pull request of #593 showed 12
checks, all successful. The two rows of this job took 33 seconds on 3.11
and 43 seconds on 3.12.

What it does not run. On :memory: there is no file, so the reads through
a second connection in test_age_history.py and
test_reset_repositories.py are skipped, and those two tests do not show
a commit that was never made. The breaks of the commit of the reset and
of age_history were killed on a file, locally, and CI does not repeat
that. tests/application is not in the lane, and neither are the
PostgreSQL tests.

Not claimed: that the lane was shown to fail on a break, or that it
checks what needs a database file.

2026-12-07. Four statements of the SQLite entry of 2026-12-06 are
corrected below and left as written.

Corrected. The SQLite entry says that no run was made on :memory:. CI
has run on it since #593, with NEUROMESH_DB_PATH=:memory: on Python 3.11
and 3.12. The checks of that lane were successful on the pull request.
No pass count was read from their logs, and no run on :memory: was made
by hand for that entry.

Corrected. The SQLite entry gives the row count of the statement of save
as the reason for the tenant conflicts that were refused for rows that
had just been created. The code does raise a conflict when the row count
is 0, and the conflicts were seen. The row count itself was not
measured, so the reason is an inference.

Corrected. The SQLite entry says that every failure began in a
repository method and none in the test. The errors were recorded with
the innermost function that raised them, and some began in code that the
repositories call: the constructors of ids, entities and enums, and the
JSON reader. What was checked is that none began in the code of the
test.

Corrected. The SQLite entry says that the flaky test was green on
PostgreSQL in every run. The run of tests/presentation on PostgreSQL
made for that entry passed, 823 tests, and it holds that test. Earlier
runs of it on PostgreSQL were not repeated for the entry.

Not claimed: that these four are the only lines of the entry that are
out of date.

2026-12-08. Slice 5 decisions: the record command of the driver and the
second key are made exact before any code is written. Nothing is built
by this entry.

Read before writing. run prints its result as JSON on standard output
and exits 0 for a run that passed and 1 for one that failed. It has no
option that saves the result, and decision 7 of ADR 0113 left storing it
to a later ADR. In a run that passed, the step job_created holds job_id,
the step worker_a_takes_job holds lease_id, and the step
stale_renew_refused holds status, body and lease_id. In a run that
failed at that last step it holds status and body and no lease_id, and
in a run that failed earlier it is not there. make_transport sends the
key only to the address that loopback_base accepts, follows no redirect,
uses no proxy and turns a failure to reach the API into the status 0.
read_key_file holds the rules for a key file. scripts/issue_api_key.py
already takes --scope with runs:record. The route answers 422 with the
reason code of a rejection, or invalid_request when it refused the
request.

The rules of slice 5.
1. The command. record takes --base-url, --key-file and --result-file,
   and all three are required. It reads the key file, then the result
   file, and only then connects, so a bad key file or a bad result file
   makes no call. An address that is not the loopback address ends the
   command with exit 2 before any call, as it does for run. The key goes
   through make_transport and nowhere else.
2. The result file. run is not changed. Its standard output is the
   result, and the operator saves it by redirection. The file is opened
   without blocking and its type is checked on the open descriptor, so a
   named pipe or a device is refused and cannot hold the command. A
   regular file is read up to a cap and one byte more, and a larger file
   is refused. The cap is set in the code slice from the size of the
   largest result the driver can make, and a test pins it between that
   size and that size plus a margin, as slice 4 pinned
   MAX_REQUEST_BYTES. The text must be UTF-8 and JSON. A repeated key in
   an object, NaN, Infinity and a nesting deeper than the parser allows
   are refused as damage and are never a crash.
3. The shape. The top level is an object with exactly ok, failed_step
   and steps, as result_to_json writes it. ok is a boolean, steps is a
   list, and each step is an object with exactly name, at and detail,
   where name is text and detail is an object. The time of a step is not
   read. When ok is true failed_step is null, and when ok is false
   failed_step is text. Anything else is a damaged file: a fixed line on
   standard error, exit 2 and no call.
4. A failed run. When ok is false the command calls no route, prints a
   fixed line on standard error and exits 1. This comes after the check
   of the shape and before anything is read from the steps, so a failed
   result, which may lack the step stale_renew_refused or its lease_id,
   is never taken for a damaged one.
5. What is sent. Exactly four fields. job_id is the job_id of the step
   job_created. lease_id, stale_renew_status and stale_renew_body are
   the lease_id, the status and the body of the step
   stale_renew_refused. Each of the two steps must be there exactly
   once. Only the named fields of a step are read, so a field that the
   driver adds to a step later changes nothing. Both ids must be text
   that parses as a UUID, and they are sent in canonical form, so what
   is sent is what was parsed and not what the file held. The status
   must be a whole number and not a boolean, and the body must be text.
   Nothing else of the file is sent. The command does not compare the
   lease_id of that step with the one of worker_a_takes_job and does not
   check the status against 409: the service reads the rows and decides,
   and a doctored file can only make a call that it refuses.
6. The call. One POST to /scenario-runs through the transport, never
   retried. A repeat is safe, because the service answers it from the
   record it keeps, so the operator may run the command again.
7. What it prints. Every end has one line, and no line holds a value
   from the file, the key or the address. 201 prints "the run is
   recorded" on standard output and exits 0. 200 prints "the run was
   already recorded" on standard output and exits 0. 422 prints "the run
   was not recorded", then a colon, a space and the detail of the
   answer, on standard error and exits 1. The detail is used only when
   it is text of at most 64 lowercase letters and underscores, which is
   what the reason codes and invalid_request are. Otherwise the line has
   no code. Any other status, 0 included, prints the line that setup
   prints for a refused call, which names the path and the status, and
   exits 1. Nothing of the body of an answer is read except the detail
   of a 422.
8. The second key. No script or option is added.
   scripts/issue_api_key.py takes --scope runs:record and --tenant
   today. The key of the record command holds runs:record and nothing
   else. The run key of ADR 0113 holds no scope, so the route answers it
   with 403. A test of slice 4 shows that a key without runs:record
   gets 403 for any body, and a test of this slice issues the two keys
   as the script does and shows the scopes of each. The record command
   cannot tell which key it was given. The route decides by scope.

Tests, written first and seen failing for the right reason. For the
result file: a missing file, a directory, a named pipe with no writer,
which must be refused without blocking, a file one byte over the cap,
bytes that are not UTF-8, text that is not JSON, NaN, a repeated key, a
nesting deeper than the parser allows, and every departure from the
shape of rule 3. For the extraction: each of the two steps missing and
repeated, an id that is not a UUID, an id written in capitals or with
braces and sent in canonical form, a status that is a boolean, text or a
float, and a body that is not text. For the failed run: no call at all,
shown by a post that raises. For the order: the key file before the
result file, and the result file before the connection. For the call:
one POST to /scenario-runs with exactly the four fields. For the output:
each status of rule 7, a 422 whose detail holds a canary, capitals or
more than 64 characters, and a canary in the file, the answer and the
key that must appear in no printed line. One test runs a whole scenario
in process through the real routes, writes the result with
result_to_json, runs the command on it and requires 201 and then 200, so
the output of run and the input of record cannot drift apart. The flag
test of issue_api_key gains the case that runs:record is granted alone.

Alternatives considered. A --result-file option on run that writes the
result was left out: it adds a write path to a command that writes
nothing, and a redirected output is checked as strictly as a written
file. Reading the result from standard input was left out because a
terminal would hold the command, and the key and the cluster already
come from files.

Deliberately not done. The public view (slice 6), the log panel (slice
7), a deployment address for the key, a retry inside the command, and a
comparison of the two lease ids or of the status in the command, because
the service reads the rows and decides.

Not claimed: safe to expose.

2026-12-08. Slice 5 code: the record command, and answers checked where
they are read. This entry says what the change built, how it was proven
and what it got wrong on the way. It adds no migration, no view, no
frontend change and no route change.

What is built. scripts/lease_scenario_files.py holds read_capped and
refuse_repeated_key, shared by the result reader and the cluster reader.
scripts/lease_scenario_record_io.py reads the result file: it is opened
without blocking and without following a link, its type is checked on
the open descriptor so that only a regular file is read, and it is read
up to MAX_RESULT_BYTES (16384) and one byte more. MAX_NESTING is 8. A
repeated key, NaN and Infinity are refused as damage.
scripts/lease_scenario_record.py extracts the four fields. The record
subcommand makes one POST and never retries. The second key needs no new
code. The driver now checks the answers where it reads them: the job id
and the lease ids must be canonical UUID text, an expiry time needs a
time zone and at most MAX_TIME_CHARS (32) characters, and a 409 body
over MAX_REFUSAL_BODY_CHARS (512) fails the step. A failed step keeps at
most MAX_FAILED_BODY_CHARS (512) characters of the answer. Deeply nested
input no longer crashes the driver, setup or the wait. setup and
load_cluster require canonical UUID ids, and load_cluster reads through
read_capped with MAX_CLUSTER_BYTES (1024).

Red before code. The reader and extractor tests failed on a missing
module. The record command tests gave 39 failed and 3 passed before the
command existed. The result cap pin failed as assert 65536 <= (8 *
2960), 1 failed and 1 passed. The nesting tests, the nesting pin and the
failed body tests failed only as an import error, and their behaviour
was proven by mutants. The one-call test of rule 6 was written after
mutant C04 survived, and C04, C04b and C04c prove it. The rule 8 tests
passed on their first run by design, because no code was added. The
shape tests were written against existing code and proven by mutants.
The bounded answer tests gave 12 behaviour failures, then 5 failed and 2
passed for the boundary tests. The CLI and cluster nesting tests gave 3
failed with RecursionError. The cluster id tests passed on the old
source (179), then 16 failed. The cluster reader tests gave 5 failed and
1 passed. Its cap pin was written after the constant and is proven by
mutants K01 and K02. The V12 test and the fixed K05 and K06 cases passed
first and are proven by mutants.

Cap decision. Rule 2 said the cap is the size of the largest result the
driver can make plus a margin. What is pinned is a multiple of one
measured passing result of 2960 bytes:
test_the_cap_is_between_two_and_eight_times_a_passing_result allows 5920
to 23680. The cap is 16384. A cap of 7056 was offered as an alternative
and not chosen. The cluster reader is pinned the same way by
test_the_cap_is_between_two_and_eight_times_a_saved_file.

Corrected. Rule 2 said the cap is a size plus a margin. It is a multiple
of a measured passing result, and the pin measures a passing result, not
the largest one the driver can make. The working value 65536 was about
22 times that result.

Corrected. A failed step stored the raw answer without a limit, so a
failed run could be refused as too large (exit 2) and never reach the
failed run exit. The answer is now cut to 512 characters, shown by
test_a_body_one_character_over_the_limit_is_cut_to_the_limit.

Corrected. With the cap at 16384 the parser recursion limit could not be
reached in the result reader on Python 3.12: the smallest failing depth
was 9997 and the deepest depth that fits was 8188. The old test of 60007
bytes failed after the cap change (1 failed, 618 passed). It is replaced
by the reader's own count of MAX_NESTING, shown by
test_the_deepest_nesting_that_fits_the_cap_is_refused_by_the_limit, and
the RecursionError catch is removed from the reader. The parser of the
422 detail keeps its catch, because the count of the reader does not
apply to an answer, and a row of 100000 pins it in
test_a_422_without_a_text_detail_prints_the_line_without_a_code.

Corrected. The shape tests passed without reaching their guard, because
the bad step lists lacked the two required steps. Mutants E07 and S02 to
S05 survived and S06 was killed. The bad steps now sit in a list that
passes otherwise, and all six are killed.

Corrected. Rule 2 says run is not changed. This change does change run:
the checks of answers, the handling of deep nesting and the cut of a
failed body.

Corrected. The job id, the lease ids and the expiry times were kept
without a limit, and a passing refusal body had no limit, so an ok
result could be one that record refuses as too large. They are bounded
as listed above, and test_limit_a_refusal_body_of_513_characters_fails
pins the refusal body.

Corrected. A deeply nested input crashed _as_dict, the setup helper
_made, _node_b_state and load_cluster. They are fixed, shown by
test_a_201_with_a_deeply_nested_body_is_a_refused_call and
test_a_deeply_nested_node_answer_ends_the_wait_as_failed. The catch
first added to load_cluster was removed again, because a cap of 1024
bytes allows at most 512 levels. Python 3.11 was not measured.

Corrected. The cluster file accepted any non-empty text as an id.
test_a_cluster_id_that_is_not_canonical_is_refused and
test_a_201_with_an_id_that_is_not_canonical_stops_setup now require a
UUID.

Corrected. load_cluster read a 10 MB file whole, followed a link and
blocked on a named pipe, and all three were probed. It now refuses each,
and a repeated key, as shown by test_a_link_to_a_good_file_is_refused
and test_a_named_pipe_with_no_writer_is_refused_without_blocking in the
cluster reader test file.

Corrected. Requiring UUIDs silently weakened status tests that used the
id x: BAD_WITH_ID and the setup fakes. Real UUIDs restored them, and
both status mutants are killed. The WRONG_CLUSTERS cases now differ from
a good file in one thing each.

Mutants. Run 1 had 53 mutants: 52 applied, 49 killed, and R04, C04 and
E07 survived. Run 2 killed C04, C04b, C04c and C14. A shape run killed
E07 and S02 to S06. A status run killed the driver and setup status
mutants. Run 3 had 42 mutants and 39 were killed. F04, K05 and V12
survived, and K05 and V12 were killed after test fixes. F04 reads one
byte too many and is the old R04 in its new place. It is equivalent,
because an oversized file is still refused and only the bytes read
differ. On the final source C01 to C22 and D01 and D02 were run again.
C14 and C15 did not apply at first, because their anchors matched more
than once, and they were run again on longer anchors. All 24 are killed,
and the source files matched their sha256 after each run.

Measured. ruff reports nothing and mypy reports no issue in 304 files.
tests/presentation, tests/application, tests/scripts, tests/architecture
and tests/support gave 2130 passed in 181.63 s on Postgres. The four new
presentation files gave 39 passed on SQLite and 39 on memory.

Not claimed. Safe to expose. That the F, K and V mutants of run 3 were
run again on the final source: only K05, K06 and V12 were checked after
the last test edit. That the nesting limit of the cluster reader holds
on Python 3.11.

2026-12-08. The transport of the lease scenario bounds each exchange.

Built. scripts/bounded_http.py holds one exchange, and make_transport
in scripts/lease_scenario_io.py sends every post and get through it. The
host must be an IP address, so no name is looked up. A redirect is not
followed and no proxy is used. Connecting, writing the request and
reading the answer share one total time of 10 s, and one socket
operation waits at most 10 s. At most MAX_ANSWER_BYTES (4096) of an
answer are read. An answer shorter than its declared length, or with
neither a length nor chunking, is refused. Each failure is the status 0
with the name of the error class and nothing else.

Limits. The largest answer of a run measured 736 bytes, and a test pins
the cap between two and eight times that size. The total time is not a
multiple of a measurement. The slowest answer measured in the test
client took 0.155 s, and 10 s leaves room for a slow start.

Corrected. The key file was read without a check of its type, without a
cap and without a refusal of links. This was fixed in #602.

Corrected. The transport read an answer without a cap and without a
total time, and it took an answer with neither a length nor chunking as
whole. Both are fixed here, shown by
test_an_answer_over_the_cap_is_a_status_of_zero,
test_an_answer_is_cut_off_by_the_total_time and
test_an_answer_ended_only_by_the_close_of_the_connection_is_a_status_of_zero.

Red before code. The tests of the header lines, the request write, the
other schemes, a short answer, an answer without a length, the connect
and a host name failed before their code. The six new tests of the
transport gave 6 failed and 62 passed. The test of one operation during
connect and the test of the handlers of the opener passed first and are
proven by mutants.

Mutants. A first run on the module had 54 mutants and 51 were killed.
H32 survived because connect sets its own timeout, and the unused
argument was removed. H34 and H35 survived until a test pinned the
handlers of the opener. The run on the final module had 53 mutants and
all were killed, 50 by a failing test and 3 by a hang. A run on the
transport had 12 mutants and T06 survived, because its test could not
tell the total time from the time of one operation. After the test was
changed all 12 were killed. The source files matched their sha256 after
the runs.

Measured. setup, run and record were played through the command line
against a uvicorn server on a new PostgreSQL database: 78 answers with
the statuses 200, 201 and 409, the largest 736 bytes, and no transport
failure. ruff reports nothing and mypy reports no issue in 307 files.
The lease scenario tests gave 393 passed on Postgres.
tests/presentation, tests/application, tests/scripts, tests/architecture
and tests/support gave 2178 passed in 208.70 s on Postgres.

Not claimed. Safe to expose. That the mutants were run on Python 3.11.

2026-12-09. The transport of the upgrade rehearsal bounds each exchange.

Built. http_post and http_get in scripts/upgrade_rehearsal.py send every
request through the bounded exchange of scripts/bounded_http.py. The
rehearsal is run by its own path, where scripts is not a package, so it
loads bounded_http.py from the file next to it by its resolved path and
looks up no name on sys.path. A module of the same name beside the
script, or beside a link to it, never receives a request or the key in
it. The check for the loopback address still comes first. A redirect is
not followed and no proxy is used. Connecting, writing the request and
reading the answer share one total time of 10 s, one socket operation
waits at most 10 s, and at most MAX_ANSWER_BYTES (2048) of an answer
are read. An answer shorter than its declared length, an answer with
neither a length nor chunking, and an answer that is not text are
refused. Each failure is the status 0 with the name of the error class
and nothing else. An answer too deeply nested to parse counts as an
answer without an id when a created row is read, and as a body that is
not JSON when the seeded rows are read back.

Limits. The largest answer of the calls the rehearsal makes, measured
against the current API, was 459 bytes, and a test pins the cap between
two and eight times that size. 2048 is 4.5 times it. The total time is
the one the lease scenario transport uses.

Corrected. http_post and http_get sent each request with urlopen. A
probe against a local server, run on main at 44c0659, showed what that
did. A 1 MB answer was read whole. A 302 was followed, and the target of
the redirect received the Authorization header. An answer of 24 bytes
sent over 11.5 s came back whole as a 200, so no total time applied.
The new tests also showed that a proxy named in the environment was
used, that a refused connection raised URLError, and that an answer
with neither a length nor chunking came back as a 200. All of this is
fixed here, shown by
test_a_redirect_is_not_followed_and_the_key_goes_nowhere_else,
test_the_key_does_not_go_through_a_proxy,
test_a_refused_connection_is_a_status_of_zero_and_never_shows_the_key,
test_an_answer_over_the_cap_is_a_status_of_zero,
test_an_answer_is_cut_off_by_the_total_time and
test_an_answer_with_neither_a_length_nor_chunking_is_a_status_of_zero.

Red before code. The first 15 tests of
tests/scripts/test_upgrade_rehearsal_bounded_transport.py gave 13 failed
and 2 passed against the old functions. The tests of the cap, the total
time and the limits failed because the names and arguments they use did
not exist yet. The others failed on a 302 that came back as a 200, on a
request that never reached the server named in the URL when a proxy was
set, on a refused connection that raised URLError, on an answer without
a length that came back as a 200, on an answer that is not text that
raised UnicodeDecodeError, and on a deeply nested answer that raised
RecursionError. The test of the get and the test of an error status
passed first, because the old code already did both. The get test is
proven by mutant U12.

Mutants. 24 breaks of scripts/upgrade_rehearsal.py were run on Python
3.12.3. A first run killed 20. U13 and U14 survived because the test of
the limits used only the defaults, where the operation time and the
total time are both 10 s, so swapping them changed nothing. U22
survived because no test started the script through a link, and U23
because no test reached the check of a missing spec. Three tests were
added: one passes 2.0 and 7.0 through a fake send, one runs the script
through a link beside a module of the same name, and one patches the
loader to return no spec or no loader. After that all 24 were killed,
22 by a failing test and 2 (U21 and U24) by errors on import, and the
same 24 were killed on Python 3.11.18. Two breaks of the catches for a
nested body, N01 and N02, were killed on 3.11.18 by tests that send a
real body of 2048 bytes, which json.loads cannot parse there. On 3.12.3
the same body parses, and U19 and U20 are killed there by the tests
that patch json.loads. The source file matched its sha256 after every
run.

Measured. The probe was run again on this branch against the same
server: the 1 MB answer is the status 0 with ResponseTooLargeError, the
302 is returned as a 302 and the target received nothing, and the slow
answer is cut off at 10.0 s with ResponseTooSlowError. On 3.11.18 a
body of 1000 nested arrays (2000 bytes) raises RecursionError in
json.loads, and on 3.12.3 bodies up to 1024 levels parse. On both
versions a created answer of that shape is refused with "returned no
id" and read_back reports a problem. One real run, python
scripts/upgrade_rehearsal.py --old v0.6.0 --new HEAD, exited 0. It
printed the seeded node, worker and job, the applied migrations 5 to
12, that the upgrade changed nothing in 7 tables and created four
tables, that the upgraded schema matches a fresh one (783 lines), that
the seeded worker held nothing and its reclaim record was found, and
that the new API served the seeded node, worker and job. The old
release answered the seeding calls and none was refused, so each was
within the cap. The output holds no key marker, and the containers,
volumes and networks after the run were the same as before it. The
same run on Python 3.11.18 exited 0 with the same migrations, the same
tables and the same schema line. It printed that the seeded worker
still held the job with the seeded command, which is the other outcome
read_back accepts. Its containers, volumes and networks after the run
were the same as before it, and its output holds no key marker. The
rehearsal calls against the current API, on a scratch database with
uvicorn, gave the largest answers GET /workers/{id} 459 bytes, GET
/jobs/{id} 210 and GET /nodes/{id} 201, and every answer carried a
Content-Length. ruff reports nothing and mypy reports no issue in 308
files. tests/scripts and tests/architecture gave 794 passed on 3.11.18
with the memory backend. tests/presentation, tests/application,
tests/scripts, tests/architecture and tests/support gave 2199 passed
in 187.90 s on Postgres with 3.12.3.

Not claimed. Safe to expose. The size in bytes of each answer of the
old release. The real runs show that none was refused.

2026-12-09. Slice 6, the view: migration 0013 creates public_scenario_runs. It names
fifteen columns of scenario_runs one by one, leaves out tenant_id, runs with the rights of
its owner, is security_barrier and joins public_demo_scope on tenant_id. It grants nothing.
scripts/grant_public_read.sql and scripts/create_public_app_role.sql name eight views and
ask for migrations up to 0013, and ADR 0098 and ADR 0099 carry entries for it. The read
port, the reader and the route are not part of this change.

Tests. tests/infrastructure/test_public_scenario_run_view_migration.py has 14 tests: the
exact columns in order, no tenant and no private column, security_barrier and not
security_invoker, no grant from the migration, an empty scope shows no rows, only the scoped
tenant shows, the row equals the row of its table, the role cannot read the base table even
with the view, and the role cannot write through the view. The
checksum of the migration is pinned in test_applied_migrations_are_frozen.py.

Mutants. Four breaks of the migration each turned tests red: the join left out, column values
swapped, security_barrier removed, and tenant_id exposed through the view. The migration was
restored and its checksum test passed afterwards.

Measured. ruff reports nothing and mypy reports no issue in 308 files. The 12 test files that
use the public views gave 433 passed in 800.48 s on Postgres, and tests/architecture gave 60
passed with the memory backend.

Not claimed. Safe to expose. That the page can say anything about a run: a test of a view
shows which columns are public, not what a page will show.

2026-12-09. Slice 6, the read port, the reader and the route: GET /public/scenario-runs.

Built. PublicScenarioRunRecord in app/application/public_read_port.py has the fifteen
columns of public_scenario_runs in their order, and the read port gains list_scenario_runs,
which takes a limit and nothing else. The Postgres reader selects those columns from
public_scenario_runs and from nothing else, newest recorded_at first with the id last, and
cuts the limit to MAX_LIMIT as it does for the other seven views. PublicScenarioRunResponse
in the public responses module has the fields of the record in the same order. The public
app serves the route with the row limit, the gate and the fixed 503 body of the other
routes, and its paths are now eight. The reader holds no query for scenario_runs, and a
test of the SQL shape names the view and refuses the table.

Tests. Each layer has its own. The port test and the SQL shape test, the response test and the
route tests each gained the eighth view. tests/infrastructure/
test_postgres_public_scenario_run_reader.py has 27 tests that run the reader as the read role
through a pool: only the scoped tenant, no scope and a moved scope, every field equal to its
column, the limit cut and refused, the order with rows that tie on recorded_at and ids that
agree with neither the insertion order nor its reverse, and a revoked grant that breaks the
read and a new one that mends it. test_public_pool_real_database.py gained two tests: the
route over the real login, pool and app, and a pair that shows the role cannot read
scenario_runs until a grant is given.

Red before code. The port test, the SQL shape test, the response test and the route
tests were written first. The first two stopped on an ImportError for the new record,
then the shape test failed because the reader held seven queries, and the route tests
failed with a 404 for the new path. The tests of the reader and of the real login were
written after their code, and the mutants below are what shows they can fail.

Mutants. 14 breaks were run, 4 in the reader query and 2 in its method, 3 in the route, 3 in
the response model and 2 in the port, and all 14 were killed. Dropping DESC, reading the
base table, swapping two columns in the query, replacing the limit by a literal, running
another query, reading with a literal limit, renaming the path, using another response model,
copying the wrong time twice, swapping two fields in the model, swapping two in the record
and giving the method a tenant each turned a test red. Dropping the id from the order is
killed by the SQL shape test and by the order test of the reader, which failed on all three
runs of that break. Two breaks were not made, because no data can tell them apart: the
database fixes stale_renew_status at 409, and the test rows use 30 for the lease length, which
is what a literal would give. The source files matched their sha256 after the run.

Measured. ruff reports nothing and mypy reports no issue in 308 files. The eight public
test files of tests/infrastructure with tests/presentation/public, tests/application,
tests/scripts, tests/architecture and tests/support gave 2035 passed in 577.39 s on Postgres
with Python 3.12.3. tests/presentation/public, the port test, the SQL shape test and
tests/architecture gave 579 passed on Python 3.11.18 with the memory backend.

Not claimed. Safe to expose. That the page can say anything about a run, which belongs to
slice 7.

2026-12-14. The public demo is live at demo.aethergrid.co.ke, published
as static files ([ADR
0119](0119-publish-the-demo-page-as-static-files.md)): the page and a
recorded response of GET /public/run, with no application server or
database published. Verified on the live site: the response equals
realRunSnapshot.ts and the Content-Security-Policy is in place.
