# ADR 0122: Check the Public Website in CI

## Status

Accepted. Written before the change.

## Context

site/ holds the public website: seven static pages, one stylesheet
and their assets, deployed by deploy-site.yml to the domain in
site/CNAME, aethergrid.co.ke. No test reads it.

Every page names https://wycliffrotich-dev.github.io/aethergrid/ as its
canonical and Open Graph URL, a host the site is no longer served from.
architecture.html and security.html name the homepage as their
canonical, which tells a search engine that those two pages are copies
of it.

## Decision

1. Tests in tests/website read every page in site/ and fail when:
   - a page's canonical URL is not its own address on the domain in
     site/CNAME, or the homepage's is not the domain root;
   - its og:url differs from that address;
   - its og:image is not a file of the site served from that domain;
   - a local link or asset it names does not exist in site/;
   - two pages share a title.
2. The domain is read from site/CNAME, so the tests follow a change of
   domain instead of repeating it.
3. Every page's canonical and og:url are corrected to pass.
4. The folder is tests/website, not tests/site, so it cannot shadow
   the site module of the Python standard library.

## Consequences

A page cannot name another host or another page as its canonical
without failing CI, and a renamed page or asset cannot leave a broken
local link behind.

## Not Claimed

That external links resolve. The tests run without a network.

That search engines have re-indexed the pages. That happens on their
schedule after the corrected pages are served.

## Alternatives Considered

Fix the tags by hand without a test. The tags were wrong on every page
and stayed wrong unnoticed, and a redesign of the site is about to
rewrite every page.

## Progress

2026-12-19. Written before the change.

2026-12-19. Built. The tests failed first, on main as merged: 14 of 23,
one canonical and one og:url failure on each of the seven pages. A test
for og:image, added while the fix was written, found the same old host
on every page and failed 7 more. A script rewrote the three tags on each
page, refusing to write unless each tag appeared exactly once, and all
30 tests passed. Putting the old security.html back by hand failed 3,
and restoring it, compared byte for byte with a copy, passed them. The
diff was three lines in each of the seven pages. The website and supply
chain tests (86), ruff and mypy passed.

2026-12-19. Status changed to Accepted. Pull request #638 passed CI run
50471677958: the changes and frontend jobs, and the PostgreSQL and
SQLite test jobs on Python 3.11 and 3.12. The browser suite was
skipped, as the changes job decides for a pull request that does not
touch the frontend. CodeQL and container hardening, which run
separately, passed on the same pull request. The merge, faca659, was
deployed by run 50472208451 of deploy-site.yml, and the served pages
were then read: /, /architecture.html and /security.html each named
their own address on aethergrid.co.ke as their canonical URL.
