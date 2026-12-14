# ADR 0112: Let a Caller Set a Bounded Retry Budget on a New Job

## Status

Accepted. This ADR decides how a caller gives a new job a retry budget,
and how large that budget may be. Nothing in it is built yet and nothing
is deployed. Each slice that is built adds a dated entry under Progress.
Related: ADR 0011, ADR 0054, ADR 0098, ADR 0106.

## Context

ADR 0106, item 1, says the demo page shows a run in which a worker stalls,
reconciliation reclaims the job, and a second worker takes a new lease. A
reclaim returns a job to the queue only while the job has retries left.
ADR 0011 decided that a job with max_retries 0 fails on its first
abandonment, and that no implicit tolerance is given.

Every job made through POST /jobs has max_retries 0. CreateJobRequest has
no field for it, and CreateJobService builds the job without one. So a
reclaim fails a job made through the API and never requeues it. The column
max_retries has existed since the baseline migration, and the public views
of ADR 0098 already carry it.

The scenario driver goes through the API with its own credentials (ADR
0106, item 1). It cannot write the column itself, so the API needs a way
to set it.

## Decision

1. POST /jobs takes an optional field max_retries. It is a JSON integer
   from 0 to 3. When it is absent the job gets 0, as before.
2. A value above 3, a value below 0, and a value that is not a JSON
   integer (a string, a decimal number, a boolean or null) are refused
   with 422 before any service runs. No job is made.
3. CreateJobService.execute takes max_retries as a keyword argument that
   defaults to 0, and stores it on the new job. It changes no other field.
4. No new scope is needed. A budget gives a key no capability it lacks. A
   command still needs jobs:execute (ADR 0054), and a job made with a
   budget and no command needs nothing more than it does today.
5. No migration is needed, because the column exists. The response of POST
   /jobs does not show the budget.
6. Reclaim is unchanged (ADR 0011). Each reclaim of a scheduled or running
   job consumes one retry. When none is left the job fails.

## Consequences

A caller can ask for up to 3 retries, so a job can start at most 4 times
where it started once before. A reclaim cannot requeue a job more often
than its budget, so the bound of ADR 0011 holds. A caller that sends no
field sees no change.

## Alternatives Considered

- **Write max_retries from the driver into the database.** Rejected. The
  driver runs through the API with its own credentials (ADR 0106, item 1).
- **A new scope for retries.** Rejected. A budget gives a key no
  capability it lacks, and the command is still gated by jobs:execute (ADR
  0054).
- **No upper bound.** Rejected. A large budget would let one job be
  reassigned many times, which ADR 0011 set out to prevent.
- **A default above 0.** Rejected. ADR 0011 says a job with no configured
  tolerance gets none.
- **A scenario in which the job fails on reclaim.** Rejected. The page
  shows a second worker taking a new lease (ADR 0106).

Not claimed: safe to expose.

## Progress

2026-11-29. Written before any code. The tests that pin the field, its
range and the service come first, then the code.

Not claimed: safe to expose.

2026-11-29. Built and tested. CreateJobRequest has an optional field
max_retries. It is a whole number from 0 to 3, read in strict mode, so a
string, a decimal such as 1.5 or 2.0, a boolean and null are refused with
422, and so are -1 and 4. CreateJobService.execute takes max_retries as a
keyword argument that defaults to 0 and gives it to the new job. The route
of POST /jobs passes the value from the request. A request without the
field makes the same job as before, the response is unchanged, and no
migration and no scope were added. Reclaim was not changed (ADR 0011).

Tests. 20 tests were added: 18 in
tests/presentation/test_create_job_max_retries.py and 2 in
tests/application/test_create_job_service_max_retries.py. Before the code
was written, 17 of the first 19 failed. The other 2 pin the default of 0
and passed on the old code, and each is covered by a break below. The case
2.0 was added with the code. The presentation, application and
architecture tests and the seed test of the upgrade rehearsal passed with
1173 tests.

Mutation check. 10 breaks of the three changed files were run against the
six test files that touch job creation, and each turned tests red as
predicted. The failing cases were:

- strict mode removed: 4
- upper bound of 4: 2
- upper bound of 2: 1
- lower bound removed: 2
- lower bound of 1: 1
- default of 1 in the request: 2
- default of 1 in the service: 1
- service drops the budget: 2
- route drops the budget: 1
- route adds one to the budget: 2

That is 18 failing cases in all. No break survived. The three files were
restored byte for byte after the run.

The sentence in Status that says nothing is built was true when written.
The lines above are left as written.

Not claimed: safe to expose.

2026-11-29. Status changed to Accepted. The slice was merged as PR 568 and
is on main at 23707b1, whose signature GitHub reports as verified. The
full suite passed with 2696 tests in 1111.89 seconds before the commit,
and the nine checks on 23707b1 passed. The decisions stand as written: a
whole number from 0 to 3 read in strict mode, no new scope, no migration,
and no change to reclaim.

Not claimed: safe to expose.

2026-12-14. The public demo is live at demo.aethergrid.co.ke, published
as static files ([ADR
0119](0119-publish-the-demo-page-as-static-files.md)): the page and a
recorded response of GET /public/run, with no application server or
database published. Verified on the live site: the response equals
realRunSnapshot.ts and the Content-Security-Policy is in place.
