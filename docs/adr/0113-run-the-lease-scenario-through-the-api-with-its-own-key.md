# ADR 0113: Run the Lease Scenario Through the API with Its Own Key

## Status

Proposed. This ADR decides how the scenario of ADR 0106, item 1, is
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
