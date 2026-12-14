# ADR 0113: Run the Lease Scenario Through the API with Its Own Key

## Status

Accepted. This ADR decides how the scenario of ADR 0106, item 1, is
driven. Nothing in it is built yet and nothing is deployed. Each slice
that is built adds a dated entry under Progress.

Related: ADR 0011, ADR 0019, ADR 0054, ADR 0106, ADR 0108, ADR 0109, ADR
0112.

## Context

ADR 0106, item 1, says the demo page shows a run in which a worker stalls,
reconciliation reclaims its job, a second worker takes a new lease, and
the first worker's stale call is refused. Every other panel reads what a
run leaves behind. The records and views exist (ADR 0107, ADR 0108, ADR
0109) and so does the retry budget (ADR 0112). Nothing makes a run.

The driver must be able to do nothing that an outside caller with a key
could not do. So it goes through the API, with a key of the demo tenant
that holds no scope, and it never touches the database.

The numbers it works with are fixed by the code. A lease lasts 30 seconds
and a worker renews it every 10. Reconciliation runs once a second. A node
counts as alive for one minute after its last heartbeat, and the scheduler
picks the alive node with the lowest fit score (ADR 0043). Through the API
a drained node cannot be put back, and a node can be removed only when it
is offline.

## Decision

1. The driver is the script scripts/lease_scenario.py. It uses only routes
   of the API, with a key of the demo tenant that holds no scope. A job it
   makes has no command, so no scope is needed (ADR 0054). It sends the
   key only to http://127.0.0.1:<port> until a deployment ADR names
   another address. The key is read from a file and is never printed or
   logged.
2. The cluster is two nodes with one worker on each, made once by a setup
   step: node A with 4 cores and 8192 MiB, node B with 2 cores and 2048
   MiB. Both workers are managed by AGENT, so the in-process loop never
   runs them, and the driver plays the agent through the API (ADR 0019).
3. Node B fits the job more tightly than node A, so B is chosen whenever
   both are alive. A run therefore starts with node A alive and node B not
   alive. The driver reads the nodes first and ends the run as failed if
   that does not hold.
4. A run goes in this order. Worker A and its node send a heartbeat. The
   driver makes a job with 1 core, 512 MiB, no VRAM and max_retries 1 (ADR
   0112). Worker A takes the job and its first lease, starts the job and
   renews the lease twice. Then A goes silent. From that moment worker B
   and its node send a heartbeat every 5 seconds. The lease of A expires,
   reconciliation reclaims the job, and the job goes to worker B on a new
   lease. Worker B starts the job, renews the lease and reports the job
   complete. Last, worker A sends one renew with its old lease id.
5. The driver records the status and the body of the answer to that renew
   exactly as the API returned them. It never writes a text of its own in
   their place.
6. Each step has a time limit. A run ends as failed, and names the step,
   when a limit passes, when the start check of decision 3 fails, or when
   the second lease is not held by worker B. A failed run is never shown
   as a success.
7. A run returns a result: its steps in order, each with a name, a UTC
   time, and the ids and answers the driver saw. Storing and showing the
   result is left to a later ADR.
8. At least one minute must pass between the last heartbeat of node B and
   the start of the next run. The driver waits for it and checks it.
9. No route, scope or migration is added or changed, and the public app is
   not touched.

## Consequences

A run takes about one minute and a cycle about two. The cluster stays at
two nodes and two workers however many runs there are. What a run leaves
goes through the same records as any other job, so the views of ADR 0109
show it.

## Alternatives Considered

- **Make node B in each run.** Rejected. A node can be removed only after
  it has been offline for a minute, so each run would wait and then
  delete.
- **Drain node A.** Rejected. The API has no way to undo a drain.
- **Write rows with SQL.** Rejected. ADR 0106, item 1, puts the driver
  outside the public app with its own credentials, and a caller of the API
  cannot write rows.
- **Run scripts/run_agent.py.** Rejected. It drops the body of a refused
  call, and the page shows the real body.
- **A key with scopes.** Rejected. Nothing in a run needs one.

Not claimed: safe to expose.

## Progress

2026-11-29. Written before any code. The tests that pin the order of the
steps, the start check and the failure when the second lease is not held
by worker B come first, then the script.

Not claimed: safe to expose.

2026-11-29. Built and tested. scripts/lease_scenario.py has the function
run_scenario. It plays the two workers through the routes of the API and
nothing else, in the order of decision 4. It returns the steps it took,
each with a UTC time and the ids and answers it saw. The calls, the sleep
and the clock are arguments, so a test runs a whole run in seconds. A run
ends as failed and names its step when the start check fails, when an
answer is not the one expected, or when worker B does not take the job
(decision 6). The answer to the stale renew is kept exactly as the API
returned it (decision 5).

Tests. 4 tests in tests/presentation/test_lease_scenario_premises.py pin
what the decisions rest on. A job with no command, made by a key with no
scope, goes to the worker on the tighter node. Start confirms it. A node
that sends no heartbeat is passed over, and a heartbeat brings it back.
They were written before the driver and passed on the code as it was. 23
tests in tests/presentation/test_lease_scenario_run.py cover the run. The
first 9 were written against a stub and all 9 failed with
NotImplementedError. They passed once the function was written. The other
14 cover the start check on node A and a bad answer at each of 13 calls.
They passed when added, and each turns red under a break below. The run
tests use the real app and move the stored times back instead of waiting.

Mutation check. 19 breaks of scripts/lease_scenario.py were run against
the 23 tests in test_lease_scenario_run.py, and each turned tests red as
predicted. The failing cases were:

- start check ignores node B: 1
- start check ignores node A: 1
- retry budget of 0 on the job: 10
- heartbeat check ignores the node answer: 1
- job check ignores the status code: 1
- job check ignores a missing id: 1
- start on A ignores the job status: 1
- start on A ignores the status code: 1
- start on B ignores the job status: 1
- start on B ignores the status code: 1
- renews on A never checked: 2
- renew on B never checked: 1
- complete on B never checked: 1
- stale renew never checked: 1
- no heartbeat from worker B and its node: 10
- step times lose their time zone: 1
- a failed run reports ok: 17
- stale renew record drops the body: 1
- second lease names worker A: 1

That is 54 failing cases in all. No break survived. The file was restored
byte for byte after the run.

The sentence in Status that says nothing is built was true when written.
The lines above are left as written.

Not claimed: safe to expose.

2026-11-30. Built and tested. The transport and the files of the driver
are in scripts/lease_scenario_io.py. make_transport gives a post and a get
that send the key only to the loopback address. The check is the one the
upgrade rehearsal uses, not a copy. A redirect is not followed and no
proxy is used, so the key cannot leave through either. A failure to reach
the API, a timeout and an answer that is not text are the status 0 with
the text transport error and the name of the error class. The message of
the error is never used, because the library puts header values into some
messages and the key is one. read_key_file reads the key from a file.
save_cluster and load_cluster keep the ids of the two nodes and the two
workers in a file, and never overwrite it. result_to_json writes the
result of a run as JSON.

Three rules of the key file go beyond what the decisions state. A file
that group or others can read is refused. A key with a space, a control
character or a character outside ASCII is refused. No error names the key.
The driver is not run by hand yet, because the command line and the wait
between runs are still to come.

Tests. 51 tests in tests/scripts/test_lease_scenario_io.py were written
against a stub and the first 41 all failed with NotImplementedError. They
passed once the code was written. The last 10 close gaps found on reading
the tests, and passed when added. The tests use a real server on the
loopback address, which also stands in for a second server that a redirect
or a proxy would reach.

Mutation check. 43 breaks of scripts/lease_scenario_io.py were run against
the 51 tests, and 42 turned the tests red that were predicted. The failing
cases were:

- key file, mask of the mode: mask sees only others 2, mask sees only the
  group 1, no mode check 4
- key file, reading: missing file 1, unreadable file 1, non ascii file 1,
  line end kept 2, ends stripped 3, empty key passes 2
- key file, characters: space allowed 4, DEL allowed 1, any becomes all 8,
  raw text returned 2
- transport, address and route: loopback check gone 7, redirect followed
  1, proxy used 1
- transport, request: key without Bearer 2, content type dropped 1, empty
  post body 1, post as get 1, get as post 1
- transport, failures: ValueError not caught 3, HTTPException not caught
  1, refusal body not text 1, refusal not read as an answer 3
- transport, timeout: post 1, get 1, not passed on 1
- cluster file: overwritten 1, field set not checked 2, empty id 1, number
  accepted 1, bad json 1, missing file 1, loaded id swapped 1, saved id
  swapped 1
- result: ok always true 1, failed step dropped 1, time not iso 1, detail
  dropped 1, steps reversed 1, step name lost 1

One break turned out different from what was predicted. When the error
message was shown instead of the class name, the test that keeps the key
out of an error failed, and so did the two tests that pin the exact text
of a refusal that is not text and of an answer that is not HTTP. That is 3
failing cases and not 1. The break is still red, and the two tests it also
turned red check the same text.

That is 76 failing cases in all. No break survived. The files were
restored byte for byte after the run.

The sentence in Status that says nothing is built was true when written.
The lines above are left as written.

Not claimed: safe to expose.

2026-11-30. Built and tested. The command line of the driver is in
scripts/lease_scenario_cli.py. It has two commands, setup and run. Each
takes three options: the base URL, the key file and the cluster file. It
is run as python -m scripts.lease_scenario_cli.

setup makes node A with 4 cores and 8192 MiB, node B with 2 cores and 2048
MiB, and then one worker on each node, both managed by an agent. A call
that is not answered with 201 and an id stops setup at once. The ids are
saved last, and the cluster file is never overwritten. Only the path and
the status of a refused call are printed. The body is the text of the API,
and the driver does not print text it does not control.

run reads the key file and the cluster file. Then it waits for node B to
go quiet. The start check needs node A alive and node B not alive, and
after a run it is the other way round. So every 5 seconds the driver sends
a heartbeat to worker A and to node A, and asks the API about node B. It
stops waiting when node B is not alive, or after 130 seconds. Then it
plays the scenario, prints the result as JSON on stdout and exits 0 when
the run is ok and 1 when it is not.

A failed heartbeat, an answer about node B that is not a 200 with a true
or false value, and the end of the 130 seconds each end the run as failed
at the step wait_for_node_b_to_go_quiet. Nothing is retried, so an outage
is not hidden, and the scenario is not played. The detail of that step
holds only statuses or the seconds waited, never a body.

A key file that cannot be used, a cluster file that cannot be read and a
base URL that is not the loopback address are each an exit of 2 with a
fixed text on stderr and no call to the API. The key file is read first.
The real sleep and the UTC clock are used only when none is given, so the
tests run with neither. The wait of 5 seconds, its limit of 130 seconds
and the exit codes go beyond what the decisions state.

Tests. 17 tests of setup were written against a stub and all failed with
NotImplementedError. 29 tests of run were written the same way. 27 failed,
20 with NotImplementedError and 7 with AttributeError because the module
had no run_scenario yet, and 2 passed because they check what the code
already did. All of them passed once the code was written. The setup file
now holds 58 tests and the run file 44.

Reading the tests found gaps, and tests were added for them before the
mutation check. A refused call with a status other than 201 and a body
that holds an id was not covered. A poll answer other than 200 with a body
that says node B is quiet was not covered. The test that runs the module
as a command failed first, because the module exited 0 and did nothing,
and it passed once the entry point was added. A base URL that is not
loopback ended in a traceback at first. It is now an exit of 2 with a
fixed text, and the tests for it check that.

Mutation check. 37 breaks of the setup half were run against its tests,
which then numbered 56, and each turned the predicted tests red: 112
failing cases. The failing cases were:

- setup, id checks: 5 breaks, 23 cases
- setup, text of a refusal: 4 breaks, 25 cases
- setup, exit on a refusal: 2 breaks, 27 cases
- setup, calls and saved ids: 5 breaks, 5 cases
- setup, cluster file exists: 2 breaks, 2 cases
- setup, key file and key: 3 breaks, 5 cases
- setup, base URL: 1 break, 2 cases
- setup, a save that fails: 4 breaks, 8 cases
- setup, success and exists text: 4 breaks, 4 cases
- setup, key error text: 2 breaks, 2 cases
- setup, arguments: 5 breaks, 9 cases

Then 58 breaks of the run half and the wiring were run against both test
files, 102 tests, and each turned tests red: 534 failing cases. 55 turned
the predicted tests red. Three breaks of the key file error also turned
the test that runs the module as a command red. The failing cases were:

- wait, interval and limit: 7 breaks, 12 cases
- heartbeats of the wait: 7 breaks, 100 cases
- poll of node B: 6 breaks, 43 cases
- result of a failed wait: 6 breaks, 96 cases
- wait before the scenario: 2 breaks, 54 cases
- exit code and output: 4 breaks, 98 cases
- arguments of the scenario call: 4 breaks, 4 cases
- real sleep and clock: 3 breaks, 3 cases
- key file and cluster file errors: 8 breaks, 29 cases
- loopback error: 5 breaks, 24 cases
- key and base URL passed on: 4 breaks, 68 cases
- module as a command: 2 breaks, 3 cases

No break survived. The files were restored byte for byte after the run.

The sentence in Status that says nothing is built was true when written.
The lines above are left as written.

Not claimed: safe to expose.

2026-12-01. Status changed to Accepted. The command line of the driver was
merged as PR 574 and is on main at a204181, whose signature GitHub reports
as verified. The full suite passed with 2877 tests before the commit, and
the eleven checks on a204181 passed.

The driver was then run by hand against a real API. The API was started
from the checkout with uvicorn on the loopback address, with the cluster
loop running, against a database of its own that was migrated to version
10. The key belongs to a tenant made for the demo and holds no scope.
setup was run once, and then run was run three times.

All three runs ended ok with 13 steps, and the last step of each is
stale_renew_refused with status 409. From the first step to the last the
runs took 68.2, 67.9 and 68.9 seconds, so a run takes about 68 seconds.

The first two runs found node B quiet at once. The third started as the
second ended, and it waited 47.1 seconds for node B to go quiet before the
start check, well inside the limit of 130 seconds.

The job of the first run has these ten events in order: JobCreated,
JobScheduled, LeaseAcquired, WorkerAssigned, JobReclaimed, JobScheduled,
LeaseAcquired, WorkerAssigned, LeaseReleased and JobCompleted. The three
runs together left 3 jobs, 3 lease reclaims, 3 lease refusals and 30
events, and no lease rows. Every job ended COMPLETED on node B with exit
code 0 and 1 retry spent of 1.

In the first run the lease was reclaimed about 0.2 seconds after it
expired, and the row says it was recovered by expired_lease. The refusal
row says the operation was renew and the reason was no_active_lease. The
stale renew was answered with 409 and a body that names the worker and
says it does not own an active lease.

The decisions stand as written. The sentence in Status that says nothing
is built was true when written. The lines above are left as written.

Not claimed: safe to expose.

2026-12-14. The public demo is live at demo.aethergrid.co.ke, published
as static files ([ADR
0119](0119-publish-the-demo-page-as-static-files.md)): the page and a
recorded response of GET /public/run, with no application server or
database published. Verified on the live site: the response equals
realRunSnapshot.ts and the Content-Security-Policy is in place.
