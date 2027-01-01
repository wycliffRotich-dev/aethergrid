# ADR 0124: Say in Plain Words What the Demo Shows

## Status

Accepted. Built in #660 (fe1c754), seen live in a browser on
demo.aethergrid.co.ke on 2026-12-25 (#663) and released in v0.9.0.
Written before the change. It amends ADR 0118, decision 2, the
list of calls the panel Checked at the lease names. Related: ADR 0036,
ADR 0108, ADR 0113, ADR 0115, ADR 0118, ADR 0119.

## Context

The demo page is read by engineers and by people who are not: hiring
managers, and buyers in banking, government and healthcare. An engineer
reads the headline, the timeline and the stored refusal and sees what
the run proves. A reader who is not an engineer meets "lease fencing",
"409" and "no_active_lease" and takes nothing away in the first seconds.

Reviewing the page for those readers found three more gaps. The refused
renew, the moment the page is about, is not in the event record, which
lists only events, so a reader scanning the record never meets it. Both
workers show OFFLINE, which is true of when the record was read, minutes
after the run ended, and reads as a dead cluster. And a reader on the
demo has no way to reach the rest of the site.

The page keeps the rule of ADR 0118: every line can be checked against
the record of the run or against the code.

## Decision

1. Under the headline the page says, in one sentence: if a worker goes
   silent mid-job, AetherGrid hands the job to another worker and
   refuses the silent one's later claims on it, so only one worker's
   result is recorded. Each part is in the record or the code: the
   reclaim and the second lease are in the record, and decision 4 names
   the claims that are refused.
2. The event record lists each refusal at its time among the events,
   marked as refused with its operation and reason, and its title counts
   the events and the refusals apart.
3. A worker status read after the run ended says so, by comparing the
   time the record was read with the time the job completed.
4. The panel Checked at the lease also names the outcome reports. Read
   for this ADR: ReportJobOutcomeService.complete, fail and cancel each
   take the lease id the worker expects (ADR 0036) and pass it to
   _finish, which releases that lease through ReleaseLeaseService before
   it saves anything. A refused release raises, so a refused report
   writes nothing, and the refusal is recorded (ADR 0108).
5. The logo links to https://aethergrid.co.ke/. The panel Checked at the
   lease still holds no link (ADR 0118, decision 3).
6. The page names no industry or buyer. A line such as "built for
   payments" can be checked against neither the record nor the code.

## Consequences

A reader who is not an engineer has one sentence to take away, and the
refused renew appears where every reader looks for what happened. Every
new line is a copy line, so the copy deck test covers its wording, and
reader.test.tsx pins each decision.

Not claimed: that a job runs once. A silent worker's process may finish
its work; what is refused is its claim on the job, so only the current
lease holder's result is recorded.

Not claimed: that work a silent worker did outside AetherGrid before its
lease was reclaimed is undone.

Not claimed: safe to expose.

## Progress

2026-12-25. Written before the change.

2026-12-25. The change is built, tests first. reader.test.tsx was
written first, one test per decision, and the event order test of
Dashboard.test.tsx was changed to expect the refusal among the events.
Against main, 8 tests failed, the seven of reader.test.tsx and the event
order test, and 145 passed. With the change the demo tests passed 153
and the frontend passed 281, and the demo build and lint were clean.
Showing "after the run" when the record was read before the job
completed failed exactly the test for that rule; restoring the file
passed all 153.

2026-12-25. The change is live. #660 passed every CI check, e2e
included, and was merged as fe1c754. The demo is published by hand
(ADR 0119), so main was built with npm run build:demo and uploaded
with Wrangler 4.177.0 to the aethergrid-demo Pages project as
deployment 5397a99f: Production, branch main, source fe1c754. Before
the upload a guard confirmed the tree was main at origin/main with no
local changes. After it, demo.aethergrid.co.ke served the bundle
demo-j-NbTYiE.js, which holds the plain sentence and "after the run"
once each, sent the Content-Security-Policy header, and served the
recorded run b0e4df10 with its 10 events unchanged. Wrangler was then
logged out, so no Cloudflare token stays on the laptop.

2026-12-25. A correction to the entry above. Deployment 5397a99f was
served, but in a browser the page said only "The record could not be
read." The checks of that entry read the bundle as text and fetched the
record with curl, and neither ran the page. The bundle had been built
without AETHERGRID_DEMO_API_ORIGIN, so it held no origin. Production
was rolled back to 5930cb9c the same morning. ADR 0125 records the
cause and makes a build without the origin fail.

2026-12-25. The change is live and seen in a browser. Main at 84e6450
(#662) was built with the origin, and its bundle, demo-CVzztfEK.js,
holds it once. Before the upload, headless Chromium loaded that build
with its read of /public/run answered by the built file, and found 11
rows in the event list, one of them the refusal, the plain sentence,
and no "could not be read". The same check on 5397a99f failed. The
build was published as deployment ec8a0165: Production, branch main,
source 84e6450. The same check then passed on demo.aethergrid.co.ke
with nothing intercepted and no console or page errors. The live page
sends its Content-Security-Policy and serves the recorded run b0e4df10
with its 10 events. Wrangler was logged out afterwards.

2027-01-01. Status changed to Accepted. It was built in #660 (fe1c754) and seen live in a browser on
2026-12-25, as the entry above records (#663). The change is in
v0.9.0, released on 2027-01-01 at 93f63f9.
