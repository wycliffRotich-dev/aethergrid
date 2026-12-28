# ADR 0129: Require CI to Pass Before a Change Reaches Main

## Status

Accepted

Related: ADR 0058, ADR 0059, ADR 0105 and ADR 0128.

## Context

The ruleset on main ("Project Main Branch") required pull requests and
signed commits, but no status checks. A pull request could merge with
failing or missing CI. The rebase of #521 (ADR 0105) showed the cost:
main had moved, and the merged result kept a whole-row node save that
had never been tested together with the new allocate.

## Decision

1. The ruleset requires these checks, each pinned to GitHub Actions
   (app 15368) so that no other app or status can satisfy them:
   test (3.11), test (3.12), test-sqlite (3.11), test-sqlite (3.12),
   frontend, changes, e2e and hardening.
2. A branch must be up to date with main before it merges, so the code
   that was tested is the code that lands.
3. The ruleset requires CodeQL code scanning results. A merge that adds
   a security alert of high or higher severity, or any alert at error
   level, is blocked.
4. The CI and Container hardening workflows run on every pull request
   with no path filter, so every required check reports on every pull
   request. e2e is skipped by a job condition when a pull request does
   not touch the frontend, and a skipped job counts as passing. changes
   is required because a failed changes job would skip e2e without
   failing anything.
5. Frontend dependency audit and README clean clone are not required.
   Their workflows have path filters, so they do not start on most pull
   requests, and a required check that never reports would block those
   pull requests for good.

## Consequences

- A pull request cannot merge while a required check fails or has not
  reported.
- A pull request that is behind main must be updated and tested again
  before it merges.
- Renaming a required job, or adding a path filter to the CI or
  Container hardening workflow, blocks every pull request until the
  ruleset is updated. Such a change updates the ruleset in the same step
  and records it here.

## Not Claimed

- That the ruleset is visible in the repository. It lives in the GitHub
  settings. This ADR is the record, and the command under How to Verify
  reads the live settings.
- That the two path-filtered workflows gate anything. They still run and
  report where their paths change.

## Alternatives Considered

- **Require the CodeQL Analyze jobs as status checks.** Rejected. They
  report that the analysis ran, not what it found. The code scanning
  rule blocks on the results.
- **Leave "up to date before merging" off.** Rejected. It saves one
  click per pull request, and the #521 rebase showed that two green
  changes can be wrong together.
- **Run the path-filtered workflows on every pull request so that they
  can be required.** Not done now. The README clean clone run is long,
  and both already run where their paths change.

## How to Verify

```bash
gh api repos/wycliffRotich-dev/aethergrid/rulesets/19165592 -q '.rules[] | select(.type=="required_status_checks" or .type=="code_scanning") | .parameters'
```

The output lists the eight checks with integration_id 15368,
strict_required_status_checks_policy true, and CodeQL with
high_or_higher and errors.

## Progress

2026-12-28. Configured in the GitHub settings and read back with the
command above. Two probe pull requests, opened from main and closed
without merging, showed the effect. #676 added one failing test:
test (3.11), test (3.12) and both test-sqlite jobs failed, and its merge
state was BLOCKED. #677 changed only a file under docs: every required
check passed, e2e was skipped, and its merge state was CLEAN.
