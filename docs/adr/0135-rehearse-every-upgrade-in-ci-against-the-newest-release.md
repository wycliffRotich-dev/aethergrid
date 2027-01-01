# ADR 0135: Rehearse Every Upgrade in CI Against the Newest Release

## Status

Proposed. Slice 1 is built, tested and rehearsed. Slice 2 is not
started.

Related: ADR 0075, ADR 0085, ADR 0110, ADR 0129, ADR 0133 and ADR 0134.

## Context

The upgrade rehearsal (ADR 0085 to ADR 0089) is the only check that a
release upgrades a database seeded through the release before it. No
workflow runs it. It runs when someone starts it before a tag. On
2027-01-01 it stopped the v0.9.0 release twice (ADR 0133, ADR 0134),
after the changes that caused each stop had merged.

It cannot simply be run on every change. compare_migrations reports
"the upgrade applied no migration" whenever the new side applies
nothing. That rule guards against a migrate step that does nothing, and
it is right for a release that adds a migration. Main at 5d1cd02 adds
none over v0.9.0, and most pull requests add none, so a rehearsal from
the newest release would fail them all. The rule is also weaker than it
looks: a migrate that applied one of two new migrations passes it.

## Decision

Slice 1, the rule.

1. The migrations an upgrade must apply are the migration files of the
   new release that the old release does not have, read from the two
   trees the rehearsal exports and builds. migration_files reads one
   tree by the file pattern of the app's loader, and a test holds the
   two patterns equal. A .sql file with another name, a version that
   appears twice and a tree with no migrations directory are errors. A
   file of the old release that the new one lacks or names differently
   is an error too, because the new release would then not hold what
   the database already applied.
2. compare_migrations takes that set. Besides what it checks today, it
   names, in version order, a new file that was not applied, a version
   that was applied and is not a new file, and a version applied under
   another name than its file. An upgrade whose new release adds no
   file and that applies nothing has no problem. The rule that an
   upgrade applies at least one migration is removed, because the
   exact rule holds it wherever it is true.
3. The tests that pinned the old rule change in the same commit. Each
   of the five test files that runs main() with a fake environment
   supplies the set its fake upgrade applies, so those tests go on
   testing what they tested.

Slice 2, the workflow.

4. A workflow of its own runs the rehearsal on every pull request to
   main with no path filter, on every push to main and by hand. Its
   permissions are contents: read, it uses no secret, its trigger is
   pull_request, and its actions are pinned by commit. The rehearsal
   makes its own database password.
5. A job named rehearsal-scope decides whether a pull request can change
   the upgrade, and the job upgrade-rehearsal runs only when it can, as
   changes and e2e do in CI. A pull request can change the upgrade when
   it touches the app tree, the Dockerfile, pyproject.toml, the two
   locks the image installs, docker-compose.yml, the rehearsal scripts
   or the workflow. A test reads every COPY of the Dockerfile and fails
   when the scope misses a source.
6. The old release is the newest tag of the form vX.Y.Z reachable from
   the commit under test, compared as numbers. No such tag ends the job
   with an error.
7. After the workflow has run on main, rehearsal-scope and
   upgrade-rehearsal are added to the required checks of the ruleset,
   and the change is recorded here with the command that reads it back
   (ADR 0129).

## Consequences

- A migration that changes existing rows, or that the migrate step
  skips, fails the pull request that adds it, not the release.
- Pull requests that touch the image run the rehearsal, a few minutes
  on a runner with no build cache. Others skip it.
- A release still runs the rehearsal on its exact commit before the
  tag.

## Alternatives Considered

- **Keep "at least one" and run the rehearsal only when a migration is
  added.** Rejected. A change to the code that reads existing rows can
  break an upgrade without a migration, and the rule still passes a
  migrate that skips one.
- **Drop the check on applied migrations in CI.** Rejected. It is what
  catches a migrate that does nothing.
- **Add the rehearsal to ci.yml.** Rejected. A change to ci.yml runs the
  e2e suite through the changes job, and a workflow of its own keeps
  the rehearsal's triggers and required checks apart.
- **Sort the tags as text.** Rejected. v0.10.0 sorts before v0.9.0.

Not claimed: safe to expose.

## How to Verify

```bash
pytest -q tests/scripts/test_upgrade_rehearsal_migrations.py
```

## Progress

2027-01-01. Written before any code. compare_migrations reports an
upgrade that applied nothing as a problem whatever the new release
holds, and no workflow runs the rehearsal.

Not claimed: safe to expose.

2027-01-01. Slice 1 built and tested. migration_files reads one exported
tree, expected_migrations takes the files only the new release has, and
compare_migrations names a new file that was not applied, a version that
was applied and is not a new file, and a version applied under another
name. main() passes the set from the two trees it exported.

Tests. Fifteen tests were added to test_upgrade_rehearsal_migrations.py
and its eleven calls of compare_migrations pass the set. The test that
pinned "the upgrade applied no migration" in main() became one that
expects a new file that was not applied to be named, and the other four
files that run main() give their fake the set their fake upgrade
applies. Run against an untouched worktree of main at 5d1cd02 the five
files gave 21 failed, 86 passed in 0.90s. Eleven failed because compare_migrations took two
arguments, seven because the new functions did not exist, one because
main raised "the upgrade applied no migration" for a release that adds
no file, one because main raised that message where a new file that was
not applied is to be named, and one because main passed a migrate that
skipped one of two new files. Each reason was counted on the traceback
line of its failure. With the change the five files give 107 passed in 0.56s, and
every test_upgrade_rehearsal file gives 324 passed in 8.29s. ruff, run with no
cache, and mypy are clean.

Mutation check. Nine breaks of scripts/upgrade_rehearsal.py were run
against every test_upgrade_rehearsal file, and each failed exactly the
expected tests:

- a new file that was not applied not named: 5
- a version applied that is not a new file not named: 1
- a version applied under another name not named: 1
- migration_files reading files that do not end in .sql: 1
- a file the new release lacks not refused: 1
- a repeated version not refused: 1
- versions kept as four digits: 2, the expected set and the message of
  the repeated version, which names the version as schema_migrations
  writes it
- the file pattern drifting from the loader's: 1
- a tree with no migrations directory not refused: 1

That is 14 failing cases. No break survived, and the script was restored
byte for byte after each. The first prediction for the four-digit break
named one test. The run failed two, the second on its message, and the
prediction was corrected, not the tests.

Not claimed: safe to expose.

2027-01-01. Slice 1 rehearsed for real, twice, against 6a78b43. From
v0.8.0, whose migration files end at 0010, the rehearsal applied
migrations 11, 12, 13 and 14 and no other, the four files the new
release adds, and passed in 74 seconds. It printed "the upgrade changed nothing in 10 tables" and
"the upgraded schema matches a fresh one (808 lines)". From v0.9.0, whose migration files are the same as the new
release's, the rehearsal applied no migration, printed no applied
version, created no table and added no column, and passed in 67
seconds. It printed "the upgrade changed nothing in 11 tables" and "the upgraded schema matches a fresh one (808 lines)". Both times the new API
served the seeded node, worker and job. On main the second run ends at
the comparison with "the upgrade applied no migration".

Not claimed: safe to expose.
