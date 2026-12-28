# ADR 0123: Rebuild the Public Website From One Approved Design

## Status

Accepted. Written before the change. Related: ADR 0119, ADR 0122.

## Context

The public website at aethergrid.co.ke is seven static HTML pages under
site/, deployed by deploy-site.yml to GitHub Pages. ADR 0122 made each
page name its own address and added tests that keep it so.

The pages undersell the system and speak in the wrong voice. They are
written as a one-person consultancy ("I help teams", "Book a
consultation"), they describe AetherGrid only as an AI tool, and they
leave out most of what the system enforces: lease fencing, two-layer
tenant isolation, scoped keys, scheduler election, rehearsed upgrades
and hardened containers, each of which has its own ADR. The tab icon on
every page is an inline SVG of a navy square and an orange dot that
does not match the logo, and the logo itself, 1.46 MB, is used as the
image shown when a page is shared.

A design for the home page was reviewed and approved on 2026-12-19. It
keeps a dark theme, puts the logo on a data center background, shows a
live illustration of a lease expiring and a stale owner being refused,
lists sixteen enforced guarantees with their ADRs, a table of claims
with what each does not claim, the technologies proven in the
repository or in production, and an About section for the founder.

There is no budget for hosting, tools or services.

## Decision

1. The site stays static HTML, CSS and small vanilla JavaScript on
   GitHub Pages, with no framework, no build step and no new
   dependency. Tests read the served files directly, as ADR 0122's do.
2. The approved design is the target for every page. Pages speak for
   the company. The founder appears in one About section, with
   experience taken only from his CV.
3. Every number and guarantee on the site must trace to something a
   reader can open: an ADR, a test, a CI run, the licence or the CV.
   A claim that cannot be traced is left out.
4. Animated illustrations are labelled as illustrations, link to the
   recorded run at demo.aethergrid.co.ke, and stop moving for readers
   who ask their system for reduced motion.
5. The rebuild ships in small pull requests, each with its own test.
   The first replaces the inline tab icon with an icon set drawn from
   the logo: an SVG for modern browsers, a favicon.ico at the site root
   holding 16, 32 and 48 pixel images, an Apple touch icon and a web
   manifest. A test requires every page to link icons that the site
   actually serves.
6. Each later pull request adds a dated entry to Progress below.

## Consequences

- The site keeps costing nothing to host, and nothing on it can drift
  from the repository without a test noticing.
- Pages grow by hand-written HTML. Shared parts such as the header and
  footer are repeated on each page, and the tests are what keep them in
  step.
- Fonts are still loaded from Google Fonts. Serving them from the site
  is left to a later pull request.

## Not Claimed

- That the new design converts more visitors. Nothing here measures it.
- That search engines will rank the new pages higher.
- That the illustration on the home page is a recording. It is labelled
  as an illustration, and the recording is the demo site.

## Alternatives Considered

- Rebuild the site in React with the operator console's toolchain.
  Rejected: it adds a build step and a dependency tree to a site that
  needs neither, and the tests would have to read built output instead
  of the files that are served.
- Use a static site generator such as Hugo or Astro. Rejected for the
  same reason: a new tool and a build step, for seven pages.
- Keep the current pages and only fix their copy. Rejected: the copy,
  the voice and the missing guarantees are spread across every page.

## Progress

2026-12-19. First pull request: the tab icons. tests/website/test_site_icons.py
was written first, and against the inline icon all 22 of its tests
failed. The icon set was added under site/assets/icons/, favicon.ico was
copied to the site root, and the inline icon on each of the seven pages
was replaced with four links: the SVG icon, favicon.ico, the Apple touch
icon and the web manifest. tests/website then passed, 52 tests. Removing
site/favicon.ico by hand failed 8 of the 22: the root favicon test and the
tab icon test of each page, since every page links it. Restoring it
passed all 22.

2026-12-19. Status changed to Accepted. Pull request #640 passed CI run
50481771637: the changes and frontend jobs, and the PostgreSQL and
SQLite test jobs on Python 3.11 and 3.12. The browser suite was skipped,
as the changes job decides for a pull request that does not touch the
frontend. CodeQL and container hardening, which run separately, passed
on the same pull request. The merge, dd55682, was deployed by run
50482190806 of deploy-site.yml, and the served site was then read: it
returned favicon.ico as image/vnd.microsoft.icon, favicon.svg as
image/svg+xml, the Apple touch icon as image/png and site.webmanifest
as application/manifest+json, all with status 200, and the home page
linked the SVG icon and favicon.ico with no inline icon left. The
decision is accepted; the rest of the rebuild lands in later pull
requests, each adding its own entry here.

2026-12-19. Design tokens. The approved design's colours, fonts, type
scale, spacing and radii were added as custom properties in a new file,
site/assets/tokens.css, which no page loads yet. Changing the colours
inside site.css would have turned all seven live pages dark and amber
while they kept their old layouts, so each page instead moves to the new
design whole, in its own pull request. tests/website/test_site_tokens.py
was written first and failed 30 of 30 with the file missing. It pins each
approved colour, requires the three approved font families, requires a
reduced-motion rule, and computes the WCAG 2.2 contrast ratio of eleven
text and background pairs. With the colours exactly as approved, it
failed one: white text on the danger red, #E5484D, measured 3.91:1,
below the 4.5:1 that AA requires for body text. The red was deepened to
#C93A3F, 5.05:1, and tests/website passed, 82 tests.

2026-12-19. Home page. site/index.html was rebuilt whole on the
approved design. It loads tokens.css and a new site/assets/home.css and
no longer loads site.css, which the other six pages keep until each is
rebuilt in its own pull request. The page carries the data centre hero,
a lease illustration driven by a new site/assets/lease-demo.js, the
evidence strip, the sixteen guarantees with their ADRs, the proof table
with its Not claimed column, the stack, who it is for, and an About
section drawn from the founder's CV; the CV, the founder's photo and the
transparent logo were added under site/assets. The illustration says it
is one, links the recorded run at demo.aethergrid.co.ke, builds its log
with DOM methods rather than innerHTML, and stops moving when the reader
asks for reduced motion. No framework, build step or dependency was
added; fonts still load from Google Fonts, and the Cloudflare Web
Analytics beacon is unchanged. tests/website/test_site_home.py was
written first and failed 9 of its 17 tests against the old page, which
loaded site.css, stated no decision count, spoke as a consultancy
("Book a consultation", "I help", "I build"), had no plain mailto link
or LinkedIn link, and had no lease panel or script. With the new page
it passed 17, and tests/website passed 99. Changing one citation on the
page from ADR 0005 to ADR 0999 failed exactly the citation test, which
reported 999 as cited but missing; restoring the file passed all 99.
The page claims 115+ decisions; docs/adr holds 120.

2026-12-19. Home page deployed. Pull request #643 passed CI run
50485135868: the changes and frontend jobs, and the PostgreSQL and
SQLite test jobs on Python 3.11 and 3.12. The browser suite was skipped,
as the changes job decides for a pull request that does not touch the
frontend. Container hardening, run 50485135761, and CodeQL, which run
separately, passed on the same pull request. The merge, 0d8b7d8, was
deployed by run 50485595430 of deploy-site.yml, and the served site was
then read. The home page and the seven files it newly depends on
(tokens.css, home.css, lease-demo.js, datacenter.webp, the transparent
logo, the founder's photo and the CV) each returned status 200 with the
expected type, and the served home page carried the new title, loaded
home.css and not site.css, contained no "Book a consultation", and kept
the Cloudflare Web Analytics beacon.

2026-12-19. Architecture page. site/architecture.html was rebuilt whole
on the approved design. It loads tokens.css, home.css and a new
site/assets/architecture.css, and no longer loads site.css. Every
sentence of the four layer descriptions and the six recovery
mechanisms, and all 24 links to their decision records, were kept as
they were. The page adds a diagram of the layers with the domain at the
centre, a row of four facts the page already stated, and a five step
strip, the life of a job, drawn from those same statements. The
consultation band became a closing box that links the system overview
and offers to talk about the reader's workload in the company's voice,
and the old footer was replaced by the home page's.
tests/website/test_site_architecture.py was written first and failed 5
of its 11 tests against the old page, which loaded site.css, had no
recovery cards in the new design, carried two consultation phrases, and
had no contact icons. With the new page it passed 11, and tests/website
passed 110. Pointing the link for ADR 0079 at a file that does not exist
failed exactly the test that opens each linked file, while the citation
test still passed, because the number 0079 exists; restoring the file
passed all 110.

2026-12-19. Architecture page deployed. Pull request #644 passed CI run
50487370261: the changes and frontend jobs, and the PostgreSQL and
SQLite test jobs on Python 3.11 and 3.12, with the browser suite skipped
for a pull request that does not touch the frontend. Container
hardening, run 50487370251, and CodeQL passed on the same pull request.
The merge, c65fc14, was deployed by run 50487822621 of deploy-site.yml.
The served architecture page and architecture.css each returned status
200 with the expected type, and the served page loaded architecture.css
and not site.css, carried no consultation wording, and linked all 24
decision records.

2026-12-19. Security page. site/security.html was rebuilt whole on the
approved design. It loads tokens.css, home.css, architecture.css for the
layout the inner pages share, and a new site/assets/security.css, and no
longer loads site.css. Every sentence of the six control areas and all
24 links to their decision records were kept as they were, and the link
to SECURITY.md stayed. The page adds a row of four facts and a strip of
five checks, key, scope, rate limit, tenant and lease fence, each taken
from a statement the page already made. The strip's heading says the
checks stand between a caller and the work rather than that every
request meets all five, because the lease fence applies to workers
reporting on their own jobs. The consultation band became a closing box
that links the security policy and offers to talk about the reader's
review. tests/website/test_site_security.py was written first and failed
6 of its 12 tests against the old page: it loaded site.css, had no
control cards in the new design, carried two consultation phrases, had
no checks strip and had no contact icons. With the new page it passed
12, and tests/website passed 122. Renaming the rate limit check failed
exactly the test that holds the five checks in order; restoring the file
passed all 122.

2026-12-19. Security page deployed. Pull request #645 passed CI run
50488685294: the changes and frontend jobs, and the PostgreSQL and
SQLite test jobs on Python 3.11 and 3.12, with the browser suite skipped
for a pull request that does not touch the frontend. Container
hardening, run 50488685271, and CodeQL passed on the same pull request.
The merge, 4da4286, was deployed by run 50489132491 of deploy-site.yml.
The served security page and security.css each returned status 200
with the expected type, and the served page loaded security.css and not
site.css, carried no consultation wording, linked all 24 decision
records, and linked SECURITY.md.

2026-12-19. Reliability page. site/how.html was rebuilt whole on the
approved design. It loads tokens.css, home.css, architecture.css for the
shared inner page layout, and a new site/assets/reliability.css, and no
longer loads site.css. Every sentence of the six failure scenarios and
of the three ways to see the system respond, and all 17 links to
decision records, were kept as they were. The scenarios are laid out as
a matrix, one row each, with what breaks, what AetherGrid does, and the
records beside it, and the hero gains the recorded run button and a row
of four facts the page already stated. The consultation band kept its
heading, its body moved from "Tell me" to "Tell us" to speak for the
company, and its button became an offer to talk about the reader's
workload beside a link to the recorded run.
tests/website/test_site_reliability.py was written first and failed 6
of its 11 tests against the old page: it loaded site.css, had no
scenario rows in the new design, carried two consultation phrases and a
first person "Tell me", and had no contact icons. With the new page it
passed 11, and tests/website passed 133. Renaming one failure scenario
failed exactly the test that holds the six scenarios in their order;
restoring the file passed all 133.

2026-12-19. Reliability page deployed. Pull request #646 passed CI run
50489839017: the changes and frontend jobs, and the PostgreSQL and
SQLite test jobs on Python 3.11 and 3.12, with the browser suite skipped
for a pull request that does not touch the frontend. Container
hardening, run 50489839083, and CodeQL passed on the same pull request.
The merge, 6c2837e, was deployed by run 50490279603 of deploy-site.yml.
The served reliability page and reliability.css each returned status
200 with the expected type, and the served page loaded reliability.css
and not site.css, carried no consultation wording and no "Tell me",
linked all 17 decision records, and showed all six failure scenarios.

2026-12-19. Open source page. site/proof.html was rebuilt whole on the
approved design. It loads tokens.css, home.css, architecture.css for the
shared inner page layout, and a new site/assets/proof.css, and no longer
loads site.css. Every sentence of the six ways to verify AetherGrid and
every one of their six destinations were kept as they were. Each card
now ends in a box that names where it leads, and the page carries the
home page's evidence strip unchanged, each headline number linked to its
proof: the decision records, the CI workflow, the commit history and
the licence. The consultation band kept its heading and offers to talk
about the reader's review beside a link to the repository.
tests/website/test_site_proof.py was written first and failed 6 of its
11 tests against the old page: it loaded site.css, had no evidence
strip, had no destination boxes, carried two consultation phrases, and
had no contact icons. With the new page it passed 11, and tests/website
passed 144. Pointing the releases card at the tags page instead failed
exactly the test that holds the six destinations in order; restoring
the file passed all 144.

2026-12-19. Open source page deployed. Pull request #647 passed CI run
50491033502: the changes and frontend jobs, and the PostgreSQL and
SQLite test jobs on Python 3.11 and 3.12, with the browser suite skipped
for a pull request that does not touch the frontend. Container
hardening, run 50491033417, and CodeQL passed on the same pull request.
The merge, 10094c6, was deployed by run 50516255145 of deploy-site.yml.
The served open source page and proof.css each returned status 200 with
the expected type, and the served page loaded proof.css and not
site.css, carried no consultation wording, showed the four linked
headline numbers, and showed all six destinations.

2026-12-19. Why page. site/why.html was rebuilt whole on the approved
design. It loads tokens.css, home.css, architecture.css for the shared
inner page layout, and a new site/assets/why.css, and no longer loads
site.css. Every sentence of the six outcomes, the three audiences and
the three things a conversation gives, and all 18 links to decision
records, were kept as they were. The hero gains the recorded run button
and a row of four facts. The section that described what a technical
consultation gives became what a conversation with us gives, laid out
as three steps, and the closing band moved from "Tell me" to "Tell us"
and offers to talk about the reader's workload beside a link to the
recorded run. tests/website/test_site_why.py was written first and
failed 7 of its 12 tests against the old page: it loaded site.css, had
no outcome cards in the new design, carried three consultation phrases
and a first person "Tell me", and had no contact icons. With the new
page it passed 12, and tests/website passed 156. Pointing the link for
ADR 0087 at a file that does not exist failed exactly the test that
opens each linked file; restoring the file passed all 156.

2026-12-19. Why page deployed. Pull request #648 passed CI run
50528525421: the changes and frontend jobs, and the PostgreSQL and
SQLite test jobs on Python 3.11 and 3.12, with the browser suite skipped
for a pull request that does not touch the frontend. Container
hardening, run 50528525491, and CodeQL passed on the same pull request.
The merge, 225e6bb, was deployed by run 50528998276 of deploy-site.yml.
The served why page and why.css each returned status 200 with the
expected type, and the served page loaded why.css and not site.css,
carried no consultation wording and no "Tell me", and linked all 18
decision records.

2026-12-19. Smooth navigation between pages. Moving between pages on the
live site jumped. Measured in headless Chrome at 1440 pixels, the nav
links sat 2 pixels higher on the inner pages than on the home and why
pages, because the inner pages marked the current link with 4 pixels of
bottom padding; each page also painted from blank, with no handoff
between them. The current link is now marked with an underline that
takes no space, and after the change the logo and the nav measured the
same on all seven pages. The shared home.css now declares a cross
document view transition, names the header so the browser holds it
still while the page underneath cross fades in 180 milliseconds, turns
the transition off for readers who ask for reduced motion, paints the
page background dark from the first frame, and keeps the scrollbar
gutter stable. Browsers without view transitions navigate as before.
No script, build step or dependency was added. The fonts still load
from Google Fonts with display swap, so a first visit can still reflow
once when they arrive; self hosting them is a later pull request.
tests/website/test_site_navigation.py was written first and failed 5 of
its 17 tests against the stylesheets on main: no view transition, no
named header, no reduced motion rule, no dark page background, and a
current link marked with padding in architecture.css. With the change
it passed 17, and tests/website passed 173. Removing the reduced motion
rule failed exactly the test that requires it; restoring the file
passed all 173. The old site.css, still loaded by the about page, is
left out of the padding check until that page is rebuilt.

2026-12-19. Smooth navigation deployed. Pull request #649 passed CI run
50529821607, and container hardening, run 50529821583, and CodeQL passed on
the same pull request. The merge, 1bff621, was deployed by run 50530331042
of deploy-site.yml, and the served home.css declared the cross document
view transition and named the header.

2026-12-19. Seamless handoff between pages. With the cross fade live,
the move between pages was still noticeable, for three reasons. The
browser fetched the next page only after the click, so a slow
connection showed a pause before the fade began. The fonts loaded with
display swap, so a page could paint in a fallback font and then reflow
when the real font arrived, just after the fade. And the Platform and
Solutions links on the home page jumped to their section instead of
scrolling. Each rebuilt page now carries one speculation rules block
that asks Chrome to prerender a page of this site, the root or any
.html page, once a reader rests on its link, so the click shows a page
that is already built; moderate eagerness keeps it to the link the
reader points at. The fonts load with display optional, so a page keeps
the fallback rather than reflowing mid view, and the cached font is
ready for the next page. Links within a page scroll smoothly unless the
reader asks for reduced motion, and the cross fade lasts 260
milliseconds on an ease curve. No script logic, build step or
dependency was added. tests/website/test_site_handoff.py was written
first and failed all 14 of its tests against main. With the change it
passed 14, and tests/website passed 187. Putting one page back on
display swap failed exactly the check for that page; restoring the file
passed all 187. Chrome 158 reported support for speculation rules and
view transitions in headless use, but headless mode did not activate a
prerendered page, so instant activation is to be confirmed in a
desktop browser after deploy.

2026-12-19. Seamless handoff deployed, and a lesson about recovering a
Pages deploy. Pull request #650 passed CI run 50530893045 and container
hardening run 50530893077. Its merge, aad19ad, failed to deploy: GitHub
Pages answered the first attempt of run 50531356093 with "Deployment
failed, try again later" after the artifact had been found and the
deployment created, while githubstatus.com reported no incident.
Re-running only the failed job then failed for a different reason. The
deploy job uploads and deploys in one job, so the re-run uploaded a
second artifact named github-pages into the same run, and deploy-pages
refuses a run that holds two. A fresh run from workflow_dispatch,
50531976794, uploaded one artifact and deployed, and the served home.css
then carried the 260 millisecond cross fade. Deleting the two artifacts
from run 50531356093 and re-running it brought the commit's checks back
to green (attempt , ). The recovery for a failed
Pages deploy is therefore a fresh run, gh workflow run deploy-site.yml
--ref main, and never a re-run of the failed job.

2026-12-19. Platform, Solutions and About open pages, not sections.
After the handoff work, every nav link moved between pages without a
visible jump except these three. They pointed at sections of the home
page, so from any other page a click opened the home page and then had
to reach a point 1,710 to 5,100 pixels down. Measured in Chrome, the
smooth scrolling added in #650 made the page show its top and then
slide down for about 600 milliseconds; without it the page snapped.
Landing directly on the section was tried and still showed a change of
page mid scroll, so the fix is structural. Platform now opens
platform.html, built from the home page's how it works and sixteen
guarantees sections word for word. Solutions opens why.html, an
existing page on the approved design that no page linked to. About
opens about.html, rebuilt from the home page's founder and stack
sections word for word. Every page carries the same seven page links
and marks only itself as current. The home page keeps its sections.
The smooth scrolling rule is removed because nothing uses it, and
site.css is deleted because no page loads it. tests/website/
test_site_nav_pages.py was written first and failed all 13 of its tests
against main; the handoff and navigation tests were extended to the two
new pages, the smooth scrolling test was inverted, and the retiring
exception for site.css was removed, which together failed 8 checks
against main. With the change tests/website passed 213. Pointing the
Security page's Platform link back at the home section failed exactly
the nav check for that page; restoring it passed all 213. In headless
Chrome, all 48 nav clicks from every page to every other page opened
at the top with no scrolling, with the logo and the nav at the same
position and the right link marked current.

2026-12-19. Pages, not sections, deployed. Pull request #651 passed CI
run 50533579593 and container hardening run 50533579613. The merge, a85654b,
was deployed by run 50534095526 of deploy-site.yml. platform.html,
about.html and why.html answered 200 and site.css answered 404.

2026-12-19. Home joins the navigation. With every nav link opening a
page, the only way back to the home page was the logo, which visitors
do not reliably recognise as a link. Every page's nav now starts with
Home, marked current on the home page. At the old spacing of 28 pixels,
eight links pushed the nav under the logo at 1024 pixels wide and onto
two lines at 768; at 20 pixels, applied at 1180 pixels and below, the
header measured the same height as the seven link layout at 1440, 1280,
1100, 1024 and 768 pixels, and on a 390 pixel phone the nav took two
rows instead of three. tests/website/test_site_nav_pages.py was
extended first and failed 9 of its 14 tests against main. With the
change tests/website passed 214. Widening the gap back to 28 pixels
failed exactly the spacing check; restoring it passed all 214. In
headless Chrome all 56 nav clicks, from every page to every other page
including home, opened at the top with no scrolling, with the logo and
the nav at the same position and the right link marked current.

2026-12-26. Below 1024px the main navigation opens from a Menu
button. Measured in Chrome before the change: from 1024px up the eight
links sat on one line beside the logo in an 88px header; below it the
nav dropped under the logo, wrapped to two lines and at 360px to three,
and the header grew to 172px. The same nav now carries the popover
attribute and the button opens it, so the browser opens and closes it,
Escape and a tap outside included, and no script was added. Browsers
give every popover fixed, centred defaults even while closed, so they
are reset for the wide layout. Checked in headless Chromium: the header
stays 88px with the links on one line at 1280px and 1024px; it is
76px at 390px and 76px at 360px, where it was 140px and
172px; the button opens all eight links, each at least 44px tall, and
Escape and a tap outside close them. Removing the rule that keeps the
nav closed failed the test for it and the browser check. Restored, both
pass.

2026-12-28. The Download CV button on the home and About pages now
serves the Lead Engineer CV, which adds the Actoz role started on
1 December 2026. tests/website/test_site_cv.py was written first and
failed 2 of its 6 tests against main: the served file was not the
approved one, pinned by its SHA-256, and its PDF metadata still named
the old Platform Engineer role. Copying in the new PDF while leaving
both labels at 40 KB failed exactly the two size label checks, one per
page, so a label that drifts from the file it describes is caught. With
the labels at 43 KB, for a file of 43,527 bytes, all 6 pass, and
tests/website with tests/architecture passed 308. Replacing the CV is
now a reviewed change: the pull request that swaps the file must update
the pinned hash in the same diff.

2026-12-28. The email signature loads its four images from the site, at
https://aethergrid.co.ke/assets/: email-logo.png and github-icon.png were
already there; aethergrid-icon.png and linkedin-icon.png are added, both
48 by 48. The earlier signature pointed at an unfilled placeholder host,
so its images were never on a public address.
tests/website/test_site_email_images.py was written first and failed 2
of its 4 checks, the two missing icons; with them added all 4 pass. Each
image must be a PNG of at most 60 KB, icons square and at least 36px,
the logo at least 300px wide.
