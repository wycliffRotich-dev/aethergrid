# ADR 0119: Publish the Demo Page as Static Files

## Status

Accepted. Deployed. Written before the change. It amends ADR 0117, decision 9,
which left deployment out, and ADR 0106, item 11. Related: ADR 0115, ADR
0116, ADR 0117, ADR 0118.

## Context

The page reads one route, GET /public/run (ADR 0116), and shows one
recorded run (ADR 0115). That route needs the public app and a database
behind it. The figures on the page are fixed, so a running server and a
database add nothing to them, and they add parts that would have to be
kept running and kept safe.

## Decision

1. The page is published as static files on a static host. No
   application server and no database is published for it.

2. The response recorded in ADR 0116, slice 4, is published at
   /public/run on the origin of the page. It is made at build time from
   realRunSnapshot.ts, so the published file and the fixture cannot
   differ. The client and its strict schema do not change.

3. The origin the page reads is the origin it is served from. It is
   given at build in the build variable of ADR 0117, decision 3, and no
   cross-origin read takes place.

4. The words say what is published: a recorded response of GET
   /public/run. A test refuses wording that says the figures are read
   live. The page keeps the words Recorded run.

5. A file of headers is published beside the page. It holds a
   Content-Security-Policy that allows only the files of the page, with
   no inline script, no inline style and no framing, and it sets the
   headers that stop content sniffing, send no referrer, switch off
   browser features the page does not use, keep the page in its own
   browsing context and require a secure connection. Tests pin the
   directives that matter. The file holds the values. The host allows
   any origin to read a file by default, so the file of headers
   detaches that header.

6. The favicon is src/demo/assets/favicon.ico, linked from demo.html.
   The sha256 of the file is recorded in the Progress section, and a
   test checks the link.

7. The host is Cloudflare Pages, as a project of its own, with a
   subdomain of aethergrid.co.ke. The folder DEMO_OUT_DIR is uploaded as
   it is built. The host serves index.html at the root, so the build
   publishes demo.html as index.html. demo.html stays the source,
   because the console owns index.html.

8. A check of the built folder, run after the build and in CI, comes in
   a later slice of this ADR.

9. Outside this ADR: a live route behind the page, monitoring, and a
   deploy from CI.

## Consequences

The published site has no server code, no database and no credential.
The page and the recorded response change together, because the response
is made from the fixture. A visitor reads a recorded response, and the
words say so.

## Alternatives Considered

The public app and a database published for the page. It would serve the
same recorded run and add a server and a database to what is published.

The response written into the page. It would remove the request and with
it the check that the page reads the route as ADR 0116 describes.

A host that cannot set response headers. The page needs the headers of
decision 5.

## Progress

2026-12-12. Written before the change.

2026-12-13. Built: the recorded response, the file of headers, the
page at the root, the favicon and the wording. The frontend suite
(273 tests), tsc, lint and the demo build passed. Not yet deployed.
The sha256 of favicon.ico:
f14b0261ffe370a887fdcdd2e04deead3a76d01d42b6256a311f6cad1d65a727

2026-12-14. Approved for public deployment and live at
demo.aethergrid.co.ke. Verified on the live site: the response at
/public/run equals realRunSnapshot.ts, the headers of decision 5 are
present and no header lets another origin read the page or the response.
