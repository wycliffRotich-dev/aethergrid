#!/usr/bin/env bash
# Publishes the demo page (ADR 0119) only after it renders in a browser
# (ADR 0126). Run it from the repository, after
# `npx --yes wrangler@4.177.0 login`. Each step stops the script on failure:
#   1. main, at origin/main, with a clean tree
#   2. the build, with the origin the page is served from (ADR 0125)
#   3. the browser check on the build
#   4. the upload
#   5. the browser check on the published page
#   6. logout, so no Cloudflare token stays on this machine
# The logout also runs if any step fails.
set -euo pipefail

LIVE="https://demo.aethergrid.co.ke"
WRANGLER="npx --yes wrangler@4.177.0"
trap '$WRANGLER logout >/dev/null 2>&1 || true' EXIT

cd "$(git rev-parse --show-toplevel)"

echo "== 1. main, at origin/main, with a clean tree"
[ -z "$(git status --porcelain)" ] || { echo "STOPPED: the working tree is not clean."; exit 1; }
git fetch -q origin main
[ "$(git rev-parse --abbrev-ref HEAD)" = "main" ] || { echo "STOPPED: not on main."; exit 1; }
[ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] || { echo "STOPPED: main is not origin/main."; exit 1; }
COMMIT="$(git rev-parse HEAD)"
echo "commit ${COMMIT:0:7}"

cd frontend
echo "== 2. the build, with the origin"
AETHERGRID_DEMO_API_ORIGIN=https://demo.aethergrid.co.ke npm run build:demo

echo "== 3. the browser check on the build"
npm run check:demo

echo "== 4. the upload"
$WRANGLER pages deploy dist-demo --project-name aethergrid-demo --branch main \
  --commit-hash "$COMMIT" --commit-message "Demo from ${COMMIT:0:7}"

echo "== 5. the browser check on the published page"
sleep 20
if ! DEMO_URL=https://demo.aethergrid.co.ke npm run check:demo; then
  echo "STOPPED: the published page does not render its record."
  echo "Roll back now: Cloudflare dashboard, Workers & Pages, aethergrid-demo,"
  echo "Deployments, the previous Production deployment, Rollback to this deployment."
  exit 1
fi

echo "== 6. logout"
$WRANGLER logout
echo "PUBLISHED: ${COMMIT:0:7} renders at $LIVE"
