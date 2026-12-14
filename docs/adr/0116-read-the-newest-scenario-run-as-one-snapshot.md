# ADR 0116: Read the Newest Scenario Run as One Snapshot

## Status

Accepted. Written before any code. It amends ADR 0115, decisions 2,
3, 11 and 13, and the paragraph of its Consequences on shared
addresses. It also amends ADR 0102, decision 1, which gives the port
one method per view.
Related: ADR 0098, ADR 0102, ADR 0103, ADR 0114, ADR 0115.

## Context

The demo page reads eight list routes, one request each. The PostgreSQL
reader of ADR 0102 takes a pooled connection for each list
(app/infrastructure/public_read/postgres_public_reader.py, the method
_read), so each list is read in a transaction of its own. Three problems
follow.

1. The page can join rows read at different moments. A run recorded, or
   a heartbeat written, between two of the eight requests gives a job,
   its events and its refusal that never existed together. Each row
   passes its schema, so the strict schemas of ADR 0115 cannot see it.
2. One view of the page costs eight requests at the limiter of ADR 0103,
   and visitors who share an address share that cost.
3. The page chooses the run and has to judge whether a list cap removed
   some of its rows. A page that says every figure is read from the
   record must not guess whether the record is whole.

Larger limits in ADR 0103 would answer only the second problem, and only
by weakening the bound that keeps one address from using the budget that
all visitors share.

## Decision

1. The read port of ADR 0102 gains one method, read_latest_run. It
   returns one frozen snapshot, or None when no run is recorded. The
   snapshot holds the newest scenario run by recorded_at, then id; the
   job of that run; the events of that job; the reclaims and the
   refusals on the lease of that run; the nodes and the workers; and the
   time of the read. That time is clock_timestamp() in the first query
   of the transaction, so it is taken after the snapshot exists; now()
   is fixed when the transaction begins, which is earlier. A row stamped
   by an application clock can still differ from it by clock skew. The
   snapshot holds no list of leases: the leases route has no row at the
   end of the run (ADR 0115, Consequences), and the lease of the run
   appears in the run, its reclaims and its refusals.
2. All of it is read in one transaction that is REPEATABLE READ and READ
   ONLY, so every row comes from one snapshot of the database. The level
   is set for that transaction alone with SET TRANSACTION. Nothing set
   for the read is left on a pooled connection.
3. The rows of the run are selected by the ids of the run, not taken from
   a list cut to the newest rows, so no list cap can drop them. Each of
   these reads has a cap of its own. When one reaches its cap, the reader
   refuses the snapshot and the route answers as it does for a failed
   read. The page never receives part of a run.
4. The nodes and the workers keep the cap and the order of their list
   routes. As ADR 0115, decision 12, says, they are the cluster at the
   time of the read, and the snapshot carries that time.
5. An application service serves the snapshot from a cache held in the
   process for a short window, which is a named constant, using a clock
   it is given. While a read is in progress, other requests wait for it
   and do not start their own, so a burst of visitors causes one read. A
   failed read is held for the same window, so a failing database is not
   asked harder as traffic grows. Each process keeps its own cache.
6. One route, GET /public/run, answers with the snapshot through a strict
   response model, and with 404 and a fixed body when no run is recorded.
   Its other failures take the same path as the list routes. It passes
   through the limiter of ADR 0103, whose constants do not change.
7. The page reads only this route, one request for one view. In ADR 0115,
   decision 11 now describes one GET where it says eight, and decision 13
   is replaced: the server chooses the run and the page filters nothing.
   The fixture is taken again from a real run, through this route.
8. Once the page reads only this route, the eight list routes are removed
   in a later slice of this ADR, so the public app serves nothing that no
   page uses. The views stay, because the snapshot reads them.
9. The ADRs name the limits and the window by their constants. Their
   values live in the code and in the tests that pin them.
10. The queries of the reader keep the shape that
    tests/infrastructure/test_public_reader_sql_rules.py holds them to,
    with these additions, each a fixed string. One SET TRANSACTION
    statement. One query that reads clock_timestamp() and no relation.
    For the job, the events, the reclaims and the refusals of the run,
    one query each that adds a single equality filter on one named
    column with a bound value, and keeps the named column list, the
    fixed order that ends with the id and the bound limit. The test
    names what the package may hold and refuses any other statement,
    whether or not it is a SELECT.

## Consequences

One view of the page is one request at the limiter. The rows on the page
come from one moment of the database. The reads behind the page are
bounded in each process by the window, not by the number of visitors.

The time on the page can be older than the moment the page loaded by up
to one window. The page shows the time of the read that the snapshot
carries.

The response model, the schema of the page and the fixture change
together, and the fixture has to be taken again. The paragraph of ADR
0115 on shared addresses no longer describes the page. Nor does its
paragraph on the schema of the leases route, because the page no longer
reads that route.

Not claimed: safe to expose.

## Alternatives Considered

Larger limits in ADR 0103. They answer only the cost of a view, and they
weaken the bound on one address.

One route that runs the eight list reads in separate transactions. It
lowers the number of requests and keeps the torn reads.

The page sending the eight requests one after another. It is slower and
keeps the torn reads.

A snapshot written once, when the run is recorded. It cannot change and
is cheap to serve, but the nodes and the workers are live and would need
a second read, and the recorder would gain a write path into the public
data.

HTTP caching in front of the app. No record decides the proxy yet
(ADR 0106, item 11), so the app cannot rely on one.

## Progress

2026-12-11. Written before any code. The slices, each with its tests
first: the port method and the PostgreSQL reader, tested as the read
role; the service with its cache; the route and its response model; the
fixture taken again; the client and the schemas of the page; the removal
of the list routes.

2026-12-11. Decision 10 added after reading the reader and its rules
test, before any code.

2026-12-11. Slice 2: the cache in front of the snapshot read, tests
first. The service is PublicRunService in
app/application/public_run_service.py. It takes the read port and a
clock. Nothing calls it yet; the route and the wiring come in later
slices.

Decision 5 left some points open. They are settled here, each by a test.
An answer of None is held like a snapshot. A failed read, a refused
snapshot included, is held for the window. The caller that made the read
gets the original exception, and callers served from the held failure
get PublicRunUnavailable, which carries nothing of it. The window starts
when the read ends, and a clock that steps back counts as expired.

One read is in progress at a time. A request waits for it no longer than
RUN_READ_WAIT_SECONDS and then gets PublicRunUnavailable. The window is
RUN_CACHE_WINDOW_SECONDS. A window or a wait that is not positive and
finite is refused when the service is made.

2026-12-11. Slice 3: GET /public/run, tests first. The response model
has the parts of the snapshot, built from the models of the list routes.
The service is made in create_public_app with a monotonic clock, and the
route passes the same gate and limiter as the others. With no run
recorded it answers 404 with a fixed body. A failed read is logged by
the request that made it; requests served from the held failure write no
traceback.

2026-12-12. Slice 4: the fixture is taken again, through GET
/public/run. A run of the lease scenario was played and recorded on a
scratch database, the public app read it as the public role, and the
file realRunSnapshot.ts is that response, byte for byte as data. Its
sha256 is
72d373397e0592825485a1f1ed1fd33e8f9653d256f346fe8fc4433ca64dd56d. No row
was written by hand. A test pins its shape, the ties of its rows to the
run, the order of its moments and the absence of a tenant, a key and the
words usage and utilization. The fixture of the eight list routes stays
until the client and the schemas move to this one.

2026-12-12. Slice 5: the client and the schemas of the page move to GET
/public/run, tests first. The client sends one request for one view. A
failure carries a reason and, for a refused status, the status, and no
longer a route. A success carries the snapshot and the time it was
fetched. The schema of the snapshot is strict in every part and holds no
list of leases. The rules of the request in ADR 0115, decision 11, are
unchanged. MAX_BODY_BYTES is unchanged and now bounds the whole answer.

The fixture of the eight list routes is removed, and so is the schema of
the leases route with its row made by hand. ADR 0115, decision 2, now
names realRunSnapshot.ts, and decision 3 now describes one strict schema
for the snapshot, built from the row schemas. The Status above is
widened to say so. Tests were added for the time limit, an answer with
no body, bytes that are not UTF-8 and a body stream that breaks.

Not claimed: safe to expose.

2026-12-14. The public demo is live at demo.aethergrid.co.ke, published
as static files ([ADR
0119](0119-publish-the-demo-page-as-static-files.md)): the page and a
recorded response of GET /public/run, with no application server or
database published. Verified on the live site: the response equals
realRunSnapshot.ts and the Content-Security-Policy is in place.
