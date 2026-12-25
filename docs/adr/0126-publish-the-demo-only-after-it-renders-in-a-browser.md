# ADR 0126: Publish the demo only after it renders in a browser

## Status

Accepted

## Context

On 2026-12-25 deployment 5397a99f published a demo page that could only
say "The record could not be read." (ADR 0125). Every check before and
after the upload read files: text in the bundle, the record fetched
with curl, the headers. None ran the page. The first publish, on
2026-12-14, was verified the same way (ADR 0119, Progress). The page was
seen to render only after a browser check, run by hand from a script
outside the repository, before and after deployment ec8a0165.

ADR 0125 stops a build without an origin. It does not stop a build with
a valid origin that serves nothing, or any other change that leaves the
page unable to render. Only running the page shows that it renders.

## Decision

1. A browser check of the demo lives in the repository:
   frontend/e2e-demo/demo-renders.spec.ts, with its own configuration,
   frontend/playwright.demo.config.ts, and the script check:demo. It
   passes only when the event list shows 11 rows, one of them the
   refusal, the plain sentence is on the page, "The record could not be
   read." is not, and there is no console or page error.
2. Without DEMO_URL the check serves the build in dist-demo with vite
   preview and answers the page's read of its record with the built
   file. With DEMO_URL it loads the published page and intercepts
   nothing.
3. CI runs the check in the frontend job, right after it builds the
   demo, on every pull request and every push to main.
4. The demo is published with scripts/publish_demo.sh. It stops at the
   first failure of: main at origin/main with a clean tree, the build
   with the origin, the check on the build, the upload, the check on
   the published page. When the last check fails, it says how to roll
   back. It logs out of Cloudflare when it ends, whether or not a step
   failed.
5. The console suite in frontend/e2e keeps its own configuration and
   does not run the demo check, and vitest excludes frontend/e2e-demo
   as it already excludes frontend/e2e.

## Consequences

A change that leaves the demo unable to render fails CI before merge,
and a page that does not render on the published site is reported as
soon as it is published, with the way back. The frontend job installs
Chromium, which adds about a minute or two to it.

## Alternatives Considered

Running the check in the e2e job. That job starts the API and a
database, which the static demo does not need, and it runs on fewer
pull requests.

A test in jsdom. The frontend suite already renders the page that way,
with the origin given directly. It does not run the built bundle, which
is where deployment 5397a99f failed.

## Not claimed

That the demo cannot be published another way. Wrangler can still be
run by hand. The script is the way this ADR records, and the reason to
use it is written at its top.

That the check of the build sees the headers of the host. Its read of
the record is answered by the test, so the Content-Security-Policy is
seen only by the check of the published page.

That the rollback is automatic. The script names the step; a person
takes it.

The 11 rows belong to the recorded run b0e4df10. A new recorded run
changes that number in the spec.

## Progress

2026-12-25. Written with the change, tests first.
tests/architecture/test_demo_publish_guard.py was added before any
other file. Against main its 5 tests failed, because the check, its
configuration, the script check:demo, the CI step and
scripts/publish_demo.sh did not exist.

2026-12-25. Green. The first run of the frontend suite failed, because
vitest collected the new Playwright spec. Its exclude list named
frontend/e2e only. frontend/e2e-demo was added to it, and a sixth test
keeps it there. Then the 6 tests passed, tests/architecture passed,
lint was clean and the frontend suite passed. Built with
https://demo.aethergrid.co.ke, npm run check:demo passed in headless
Chromium. Built instead with http://127.0.0.1:9, an origin the build
accepts but that serves nothing, the check failed on the event list,
which is the gap that ADR 0125 leaves open. Rebuilt with the real
origin, it passed again.

2026-12-25. Merged as d231efa (#664), whose CI ran the check on the
demo it built. The demo was then published for the first time through
scripts/publish_demo.sh, from main at d231efa, and every step passed
in order. The tree was clean at origin/main. The build with the origin
made the bundle demo-CVzztfEK.js. The check on the build passed. The
upload made deployment 9b695528 and sent no new file, because the six
files of the build were already on the host from deployment ec8a0165:
the page did not change. The check on demo.aethergrid.co.ke, with
nothing intercepted, passed. Wrangler logged out.

2026-12-25. The *.sh rule of .gitignore, which came in with an
unrelated change in #254, hid scripts/publish_demo.sh when it was
written: git status did not list it, and it was added with git add -f.
.gitignore keeps the rule and now makes one exception, !scripts/*.sh,
so a new script under scripts/ is seen like any other file. Before the
change the rule hid no file on the machine outside
frontend/node_modules, so the exception shows nothing that was hidden.
test_scripts_are_not_ignored.py failed both of its first two tests on
main and passes with the exception. Its third test keeps other shell
files ignored. Removing the exception failed the first two again;
removing the rule instead failed only the third. Restored, all pass.
