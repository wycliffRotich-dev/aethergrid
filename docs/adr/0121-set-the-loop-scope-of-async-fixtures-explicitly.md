# ADR 0121: Set the Loop Scope of Async Fixtures Explicitly

## Status

Accepted. Written before the change. Related: ADR 0100.

## Context

pytest-asyncio 1.5.0, pinned in requirements-dev.lock, warns at the
start of every run that asyncio_default_fixture_loop_scope is unset. The
warning comes from its pytest_configure hook, so it is raised before any
test runs, and it says that a future version will default the loop scope
of async fixtures to the function scope. A deprecation that becomes an
error would turn CI red on a dependency bump, with no change to the code.

The suite has ten async tests, each marked with pytest.mark.asyncio, and
no async fixtures: no async def fixture, no pytest_asyncio.fixture and no
loop_scope argument anywhere in tests.

## Decision

1. pyproject.toml sets asyncio_default_fixture_loop_scope to "function",
   the value pytest-asyncio has announced as its future default.
2. With no async fixtures, "function" and "fixture-scope" behave the same
   today, so choosing the future default changes nothing now. An async
   fixture added later with a wider scope must name its loop scope.
3. A test runs pytest with PytestDeprecationWarning turned into an
   error and expects it to start, so the setting cannot be removed
   without a failing test.

## Consequences

The warning is gone from every run. A later pytest-asyncio release that
removes the old default does not change how the suite runs.

## Not Claimed

That the suite is free of other deprecation warnings. The test checks
only that pytest starts with PytestDeprecationWarning as an error.

## Alternatives Considered

"fixture-scope". It keeps today's behaviour, which is the same as
"function" while there are no async fixtures, and would leave the next
async fixture to inherit a default that pytest-asyncio is removing.

Silence the warning with filterwarnings. It hides the decision instead
of making it.

## Progress

2026-12-19. Written before the change.

2026-12-19. Built. The test failed first: pytest, started with
PytestDeprecationWarning as an error, stopped at configure time on
"asyncio_default_fixture_loop_scope is unset". pyproject.toml then set
it to "function", and the test passed. Removing the line by hand failed
it again, and restoring pyproject.toml, compared byte for byte with a
copy, passed it. The ten async tests passed against PostgreSQL with the
warning absent from their output. All 56 supply chain tests, ruff and
mypy (309 source files) passed.

2026-12-19. Status changed to Accepted. Pull request #636 passed CI run
50460645830: the changes and frontend jobs, and the PostgreSQL and
SQLite test jobs on Python 3.11 and 3.12. The browser suite was
skipped, as the changes job decides for a pull request that does not
touch the frontend. CodeQL, container hardening and the readme check,
which run separately, passed on the same pull request.
