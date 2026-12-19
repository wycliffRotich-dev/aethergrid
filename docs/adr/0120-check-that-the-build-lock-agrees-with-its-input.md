# ADR 0120: Check That the Build Lock Agrees With Its Input

## Status

Accepted. Written before the change. It amends ADR 0100, which left
open whether Dependabot updates the lock files made by uv pip compile.
Related: ADR 0060, ADR 0100.

## Context

ADR 0100 makes requirements-build.lock the record of pip and setuptools,
compiled from requirements-build.in. Every install reads the lock. The
input is read only when the lock is made.

Pull request #632, opened by Dependabot, changed requirements-build.in
from pip==26.3 to pip==26.3.1 and left requirements-build.lock at
pip==26.3. CI passed, because every install reads the lock, and the
pull request was merged. The repository then said two things about pip,
and nothing failed. ADR 0100 had named this as not observed. It is now
observed: Dependabot changes the input and not the lock.

## Decision

1. A test in tests/supply_chain reads requirements-build.in and
   requirements-build.lock and fails when they disagree: a package
   pinned with == in the input whose locked version differs, a package
   whose locked version is below a >= bound in the input, or a package
   named in the input that the lock does not hold.
2. Package names are compared in their normalized form (PEP 503), so a
   difference in case or in - and _ is not a disagreement.
3. As ADR 0100, decision 5 requires, the checker has tests that feed it
   bad inputs and expect each to be flagged.
4. The lock is regenerated with the command in ADR 0100, decision 1, so
   that it records pip 26.3.1 with the hashes the registry gives.

## Consequences

A pull request that changes requirements-build.in without the lock
fails CI. A Dependabot pull request for the build input now needs the
lock regenerated in the same branch before it can merge, which is ADR
0100, decision 6, made a check instead of a habit.

## Not Claimed

That requirements.lock and requirements-dev.lock agree with
pyproject.toml. Those inputs give lower bounds, not pins, and are not
checked by this change.

That the hashes in the lock are the registry's. The test compares
versions. The hashes are checked by pip on every install.

## Alternatives Considered

Stop Dependabot from proposing changes to requirements-build.in. It
would hide new releases of pip and setuptools, including security
fixes, and leave the gap for a change made by hand.

Install from requirements-build.in in CI. It would resolve fresh and
undo ADR 0100.

## Progress

2026-12-19. Written before the change.

2026-12-19. Built. The test failed first, on the repository as merged,
with one disagreement: pip: input pins 26.3.1, lock holds 26.3. The
lock was then regenerated with the command in ADR 0100, decision 1, by
uv 0.13.8. The diff changed pip from 26.3 to 26.3.1 and its two hashes,
and nothing else: setuptools stayed at 84.2.1. The test passed. Putting
the old lock back by hand failed it again, and restoring the new lock,
compared byte for byte with a copy, passed it. The venv installed pip
26.3.1 from the new lock with --require-hashes, so the hashes are the
ones the registry serves. All 55 supply chain tests, ruff and mypy (309
source files) passed.

2026-12-19. Status changed to Accepted. Pull request #634 passed CI run
50455132885: the PostgreSQL and SQLite test jobs on Python 3.11 and 3.12 and the
frontend job. The browser suite was skipped, as the changes job decides
for a pull request that does not touch the frontend. CodeQL and the
container hardening workflow, which run separately, passed on the same
pull request.
