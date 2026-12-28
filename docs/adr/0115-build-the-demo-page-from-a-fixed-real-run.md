# ADR 0115: Build the Demo Page From a Fixed Real Run, With Its Boundaries Under Test

## Status

Accepted. The first slices of the demo frontend were written in the
working tree before this ADR and none of them is merged, so this ADR
comes before the first commit. Related: ADR 0094,
ADR 0098, ADR 0102, ADR 0106 (item 8), ADR 0113, ADR 0114.

## Context

ADR 0106, item 8, says the demo page is a separate frontend entry. It
calls only the /public routes, with no Authorization header and no key,
and it does not use the existing client, AuthGate or the heartbeat hook.
ADR 0113 and ADR 0114 now give a recorded run of the lease scenario
through public views. What is left is the page.

Three things can go wrong on a public page that reads a database it does
not own. A route can gain a column, and the page shows it before anyone
has decided it is public. Code in the page can reach something a public
page must not: storage, cookies, a key, code of the private app, or a
host that is not the public API. The page can say more than the record
shows. This ADR puts a test in front of each.

## Decision

1. The code is in frontend/src/demo. Nothing in it imports from the rest
   of frontend/src. src/demo/client.ts is the demo's own file and shares
   nothing with src/api/client.ts. The page has its own entry, built by
   its own configuration, in a later slice.
2. src/demo/fixtures/realRun.ts holds the eight public routes of one real
   run of the scenario, taken from a scratch database through the routes
   as they answer. It holds no key and none of the columns that ADR 0098,
   decision 3, keeps private. Tests read it, so every field the page
   shows comes from data the system produced.
3. src/demo/schemas.ts has one strict schema for each route. A field the
   schema does not name fails the parse. Text fields such as status and
   event type are not closed lists, because another run can hold a value
   this one does not. Which fields may be null follows
   app/presentation/public/responses.py. A node carries the three
   allocated_* fields that ADR 0102 describes, although the column list
   of ADR 0098 does not name them.
4. The body of the refused renew is shown as text of the API only when
   it parses to one key, detail, that holds a string.
5. The boundary checker is src/tooling/demoBoundary.ts. It parses every
   file under src/demo with the TypeScript parser. Its test lists
   deliberate violations by name and scans the real tree. The rules:
   - A file imports only react, react-dom/client, zod and files inside
     src/demo. A test file may also import vitest and the Testing
     Library packages. require and import() are refused.
   - fetch is used only in src/demo/client.ts and its test.
     XMLHttpRequest, WebSocket, EventSource and sendBeacon are refused.
   - localStorage, sessionStorage, indexedDB, cookieStore and
     document.cookie are refused.
   - eval, new Function, a string passed to a timer, innerHTML,
     outerHTML, insertAdjacentHTML, document.write and
     dangerouslySetInnerHTML are refused.
   - The clipboard is used only in src/demo/copyText.ts.
   - An Authorization or X-API-Key header and a Bearer value are
     refused.
   The checker is a tripwire and not a sandbox. Direct use is caught.
   Putting a global into a variable and calling it there is not. The
   built bundle is scanned in a later slice, as a second check.
6. The page shows no panel that has no record behind it. It has no
   tenant panel, no log panel, no system health, no database status and
   no health chart. ADR 0106, items 5, 6 and 7, stay unbuilt, each with
   an ADR of its own. The page says so in a block of its own.
7. The wording comes from a copy deck with a test. It refuses "Proven
   Safe", which ADR 0106 item 10 replaces with "Checked at the lease",
   the sentence "A job is reclaimed only after its lease has expired",
   the words "renew or release" for a refusal, and the words usage and
   utilization (ADR 0102). "Live Demo" is not used, because ADR 0106,
   item 9, allows it only while a run is real. The page says Recorded
   run and gives the time of the record. Another test checks that every
   number, id and time on the page is a field of the record or a line of
   the copy deck.
8. The positions on the timeline are computed from the times of the
   record by a pure function with its own test. They are never taken
   from a picture.
9. The logo is the project's own file. A copy with a transparent
   background is a stand-in on the dark page until a vector file exists.
10. This ADR adds no dependency. zod and react are already in
    frontend/package.json. Fonts that are served from the page itself
    need a decision of their own.
11. src/demo/client.ts is the only file that calls fetch. It takes an
    origin and nothing more: https, or http only for 127.0.0.1 and
    localhost, with no user, path, query or fragment. It sends one GET to
    each of the eight routes, all at once, with no headers, no
    credentials, no cache, no referrer, redirects refused and a time
    limit of 10 seconds. The public app lets no request header through
    CORS, and a request with none needs no preflight, so one load is
    eight requests to the limiter of ADR 0103. A failed request is not
    retried. A failure carries the route and, for a refused status, the
    status, and never the text of a response or of an error. When more
    than one route fails, the first in the order of the routes is the one
    reported. Each body is read in chunks and dropped once it passes
    1 MiB, before it is kept. A route answers at most 100 rows
    (ROW_LIMIT in app/presentation/public/app.py), so the cap leaves a
    wide margin. The margin is an estimate until it is measured on a live
    route.
12. The nodes and workers routes answer for the cluster at the moment
    they are read, not for the time of the run, and the heartbeats of a
    later run change them. The page labels that panel with the time it
    was read and does not show it as the state during the run.
13. The list routes hold every recorded run. The page takes the scenario
    run with the newest recorded_at and keeps only the rows of its job
    and its lease: the job, its events, its reclaim, its refusal, and the
    workers and nodes those rows name. Each list route answers at most
    100 rows, so an older run can lose rows to the cap. When a row the
    run names is not in the lists, the page shows no run and says the
    record could not be read in full. It never draws part of a run. How
    the page knows it holds every event of the job is decided with the
    test of that slice, after the order of each route is read from the
    code.

## Consequences

The page cannot show a figure that is not in the record, and a column
added to a route stops the parse, so the page shows an error and no rows
until the schema is changed on purpose.

A change to a public route now has a second place to change: the strict
schema and the fixture. The fixture is a record of one run and has to be
taken again when a route changes shape. The checker costs one test file
and has to be kept in line with the rules of decision 5.

Because the leases route has no row at the end of the run, its schema
rests on ADR 0098 alone. Its test uses a row built from real ids and
labelled as made by hand.

The limiter of ADR 0103 keys a client by its IPv4 address and gives it a
bucket of 20 requests refilled at 2 a second. A load is 8 requests, so
one address gets two loads at once and then one every 4 seconds. People
behind one address, such as an office network or the NAT of a mobile
carrier, share that bucket, and the third of them to open the page at
the same moment gets 429 on some routes. The page shows that as an error
and does not retry. The size of the bucket is decided under ADR 0103
before the page is deployed.

Not claimed: safe to expose.

## Alternatives Considered

ESLint rules in place of the checker. A rule cannot resolve a relative
import to decide whether it leaves src/demo, and a list of deliberate
violations is not a test of the rule that is run in the editor.

The types and client of src/api. ADR 0106, item 8, rules them out, and
they carry the handling of a key (ADR 0024).

Schemas that drop unknown fields. A private column added by a later
migration would pass without a sound.

Sample data written by hand. No field of it would have come from the
system.

## Progress

2026-12-11. Written before the first commit of the frontend. Three
slices are in the working tree. The fixture, whose sha256 is
74061237ab9cbe01c8a36b96a4a492af91def27e4054150223125a5c88dd87a3. The
boundary checker with its tests, red first. The strict schemas with
their tests, red first. One schema was corrected at once: the timeout of
a job may be null in PublicJobResponse, and the first schema said it
could not.

Not claimed: safe to expose.

2026-12-11. The client is built, red first. Twenty-one tests fixed its
requests, its base URL, its result and its failures before any code, and
a stub that always failed showed them red by assertion. Three more tests
then fixed the cap on a body, red first: a body of exactly 1 MiB passes,
one byte more is refused, and a long stream is cancelled soon after the
cap. The frontend has 131 tests and all pass. Decisions 11, 12 and 13
and the paragraph on shared addresses were added the same day, before
the first commit.

Not claimed: safe to expose.

2026-12-14. The public demo is live at demo.aethergrid.co.ke, published
as static files ([ADR
0119](0119-publish-the-demo-page-as-static-files.md)): the page and a
recorded response of GET /public/run, with no application server or
database published. Verified on the live site: the response equals
realRunSnapshot.ts and the Content-Security-Policy is in place.

2026-12-28. The demo page fits a phone and its timeline can be read.
Measured on the published page at 360, 390 and 430px: the page was
698px wide, because the timeline drawing had a 640px minimum width and
a grid card cannot shrink below its content. Its text was 13 units in
a drawing 2000 units wide, so 4.16px tall on a phone and 7.79px at
1280px. The drawing is now 1000 units wide and never shown narrower
than 1000px, so its text is never drawn below its own size; on a
narrow screen it scrolls inside its card, and the card carries min-w-0
so it shrinks to the screen. Positions still come from the same pure
function (decision 8); only LEFT, SPAN and SVG_WIDTH changed.
frontend/e2e-demo/demo-fits-phones.spec.ts was written first and failed
4 of its 6 checks against main. With the change all 7 browser checks
pass, including that no timeline label overlaps another or leaves the
drawing, and the 153 demo unit tests pass. Removing min-w-0 alone made
the page 1058px wide and failed exactly the two width checks; restored,
all pass.

2026-12-28. The phone fix is live, published as b3062e1 through
scripts/publish_demo.sh, whose browser checks passed on the build
before the upload and on the published page after it. Measured on
demo.aethergrid.co.ke in headless Chromium: the page is 360, 390 and
430px wide at those widths, where it was 698px, and the box of the
smallest timeline label is 18px tall, where it was 5px; its font is
13px drawn at its own size. Below about 1034px of screen, which
includes phones and a 768px tablet, the 1000px timeline scrolls
sideways inside its card while the page does not. This was chosen over
shrinking the drawing to the card, which is what made its text
unreadable.
