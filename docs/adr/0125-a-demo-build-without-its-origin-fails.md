# ADR 0125: A demo build without its origin fails

## Status

Accepted

## Context

The demo page reads one build variable, AETHERGRID_DEMO_API_ORIGIN
(ADR 0117, decision 3), and is served from that origin (ADR 0119,
decision 3). When the variable is missing, the page says that the
record could not be read. That is the right answer for a page with no
origin, but nothing stopped such a page from being built.

On 2026-12-25 the change of ADR 0124 was built on a machine where the
variable was not set. The build passed, its bundle held no origin, and
deployment 5397a99f served a page that said only "The record could not
be read." The checks after the deploy looked for text in the bundle
and fetched the record with curl. Both passed, because neither ran the
page. Production was rolled back to deployment 5930cb9c, whose bundle
holds the origin.

The tests did not catch it because they give the origin to the page
directly. CI did not catch it because it built the demo without the
variable, so the page CI built could not have read its record either.

## Decision

1. A build of the demo fails unless AETHERGRID_DEMO_API_ORIGIN holds an
   origin the page accepts. The step requireOrigin, in
   src/tooling/demoOrigin.ts, runs on vite build only, so the dev
   server is unchanged.
2. What the page accepts is decided in one place. originOf moves
   unchanged from src/demo/client.ts to src/demo/origin.ts. The client
   applies it before any request and the build before any page is made,
   so the two cannot disagree.
3. CI builds the demo with https://demo.aethergrid.co.ke, the origin it
   is served from, so the page CI builds is the page that is published.
4. ADR 0117, decision 3, is kept. A page given no origin still says
   that the record could not be read; this decision only keeps such a
   page from being built.

## Consequences

A build without the variable stops with an error that names it.
Whoever publishes the demo sets it, as the published page always
needed. A local build can still use http on 127.0.0.1 or localhost, as
the client allows.

## Not claimed

That the origin is the one the page is served from. An https origin of
another host passes the build, and the Content-Security-Policy of the
page, connect-src 'self', then refuses the read in the browser. Loading
the published page in a browser catches that; this check does not.

That the page renders. The build checks the origin and nothing else.

## Progress

2026-12-25. Written with the change, tests first. demoOrigin.test.ts
and two tests in demoBuild.test.ts were added before any code. Against
main the first file failed to load, because src/demo/origin.ts and
src/tooling/demoOrigin.ts did not exist, and the two new tests failed;
117 tests passed.

2026-12-25. Green. src/tooling and src/demo pass 288 tests in 20
files, lint is clean and tests/architecture passes. Without the
variable, npm run build:demo stops with exit 1 and says that it is not
set. With https://demo.aethergrid.co.ke it passes and the bundle holds
the origin once. Removing requireOrigin(originOf) from the plugins
failed exactly the test that requires it, 1 of 135 in src/tooling.
With it removed, vite build without the variable passed and made a
bundle with no origin, which is the failure of deployment 5397a99f.
Through npm run build:demo, tsc stopped first on the two imports the
removal left unused. Restoring the file, byte for byte, passed all 288
tests and made a build without the variable stop again.

2026-12-25. Merged as 84e6450 (#662); its CI built the demo with the
origin. The build of that commit was checked in headless Chromium
before and after it was published as deployment ec8a0165, and ADR 0124
records the results. The check is a script run by hand, outside the
repository. Making it part of the publishing steps is left open.
