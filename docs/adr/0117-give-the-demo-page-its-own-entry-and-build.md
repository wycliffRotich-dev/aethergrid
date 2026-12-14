# ADR 0117: Give the Demo Page Its Own Entry and Build

## Status

Accepted. Written before the first commit of the entry. Related:
ADR 0106 (item 8), ADR 0115 (decisions 1 and 10), ADR 0116.

## Context

ADR 0115, decision 1, says the demo page has its own entry, built by
its own configuration, in a later slice. The operator console and the
demo page differ in their HTML, their assets, their styles and the
settings they read at build time. This ADR gives the demo its own file
for each, so that the two builds share none of them by default.

The page makes one request to one origin and loads nothing from any
other host.

## Decision

1. The HTML entry is frontend/demo.html and its script is
   src/demo/main.tsx. The HTML refers to no other host and holds no
   inline script and no inline style. A test reads the file and
   checks this.
2. src/demo/start.tsx takes a root element and an origin, calls
   loadRun once, and renders App in React.StrictMode with that one
   promise. A test with a fake fetch checks that one view is one
   request. main.tsx only reads the origin and calls start, so it
   holds no logic of its own.
3. The origin is one build variable whose name starts with
   DEMO_ENV_PREFIX of vite.demo.config.ts. import.meta.env is read in
   src/demo/main.tsx and nowhere else in src/demo, and a test checks
   that. When the variable is absent, or loadRun does not accept it,
   the page shows the text for a record that could not be read. No
   origin is written in the source.
4. vite.demo.config.ts is the demo's own configuration. It has its own
   input, its own output directory (DEMO_OUT_DIR), no public
   directory, and DEMO_ENV_PREFIX as its only env prefix. Its PostCSS
   plugins are listed in the file, with tailwind.demo.config.js, whose
   content is demo.html and src/demo and nothing else. The console's
   vite.config.ts, postcss.config.js and tailwind.config.js do not
   change.
5. src/demo is already covered by tsconfig.app.json, so the demo has no
   tsconfig of its own. vite.demo.config.ts is added to
   tsconfig.node.json, so that tsc -b checks it.
6. The page uses a system font stack and serves no font file.
7. package.json gets dev:demo and build:demo and no dependency. The
   dev server binds to the loopback address at DEMO_DEV_PORT with
   strictPort.
8. The demo build is added to CI in this slice, and to the local
   parity steps. DEMO_OUT_DIR is named in frontend/.gitignore and in
   the ignore list of the ESLint configuration.
9. Outside this ADR: deploy configuration, the scan of the built
   bundle, the favicon, and fonts that the page serves.

## Consequences

There are two build pipelines. A change meant for both is made in
both.

A build without the origin variable shows the same text as any record
that could not be read.

The dev server does not move to another port when DEMO_DEV_PORT is
taken, so the origin is the same on every run.

Not claimed: safe to expose.

## Alternatives Considered

A second input in the existing Vite configuration. It would share one
public directory, one env prefix and one PostCSS setup with the
console, which are the three things this ADR keeps apart.

The origin read at run time from a file served beside the page. It
adds a second request.

The origin written as a constant in the source. Each deployment would
then need a source change, and a test could not fake it.

## Progress

2026-12-12. Written before any file of decisions 1 to 7 existed.

2026-12-12. Decisions 1 to 8 are built, tests first. The entry, the
start function, the build configuration, the style files and the package
scripts each have tests that were seen failing before the code existed.
The Vitest configuration lets the stylesheet of the demo keep its
content, so that a test can read it; every other stylesheet stays empty
in tests. The demo build runs in CI after the console build. A built
page holds one module script and refers to no other host.

2026-12-12. Tests first: a load that does not complete, and a recorded
time that the rule of the schema does not accept, show the text for a
record that could not be read. The logo of the page is a smaller copy of
the project's own file, docs/assets/logo.png.

Not claimed: safe to expose.

2026-12-14. The public demo is live at demo.aethergrid.co.ke, published
as static files ([ADR
0119](0119-publish-the-demo-page-as-static-files.md)): the page and a
recorded response of GET /public/run, with no application server or
database published. Verified on the live site: the response equals
realRunSnapshot.ts and the Content-Security-Policy is in place.
