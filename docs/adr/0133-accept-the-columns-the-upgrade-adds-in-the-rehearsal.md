# ADR 0133: Accept the Columns the Upgrade Adds in the Rehearsal

## Status

Accepted. The upgrade rehearsal accepts a column that an upgrade adds
after the existing ones when it holds one value in every row, prints it,
and still compares every row on the columns from before.

Related: ADR 0071, ADR 0085, ADR 0087, ADR 0110 and ADR 0132.

## Context

The rehearsal exports every table before the upgrade and again after it,
and compare_snapshots compares the two exports (ADR 0085). When the column
list of a table differs between the two, it names the change and moves to
the next table without comparing a single row of that table.

Migration 0014 adds the column version to public.jobs, BIGINT NOT NULL
DEFAULT 0 (ADR 0132, Decision 5). On 2027-01-01 the rehearsal from v0.8.0
to c3b4ffa, the commit meant for v0.9.0, applied migrations 11 to 14 and
stopped at the comparison with one difference: public.jobs, columns
changed, the list after the upgrade ending in version. The migration did
what ADR 0132 decided. The rehearsal had no rule for a column that an
upgrade adds to a table that already exists, as ADR 0110 gave it one for a
table that the upgrade creates.

Adding a column with a constant default, or a nullable column with no
default, is the kind of change that an older image survives (ADR 0071,
decision 7), so it will recur. A rule that only turned the difference off
would also stop comparing the rows of the table, which is the part of the
check that matters most.

## Decision

1. When the columns of a table after the upgrade begin with its columns
   before the upgrade, in the same order, every further column is a column
   the upgrade added. Any other change to the column list stays a
   difference in the form it has today: a column dropped, renamed or moved,
   and a column added before one that existed.
2. The rows of a table with added columns are compared as the rows of any
   other table, on the columns it had before the upgrade. A row removed, a
   row added and every changed value are named.
3. An added column must hold one value in every row of the table. A column
   that holds more is a difference, in the form: table: the added column C
   holds N values, expected one. A constant default, or a column with no
   default, writes one value in every row. A migration that fills a column
   with values that differ from row to row is a finding, and decision 4 of
   ADR 0085 says it is recorded and not hidden.
4. added_columns(before, after) returns one line per added column, the
   tables in order and the columns in the order of the export: the upgrade
   added the column T.C, holding V in N rows, with a null shown as null and
   one row in the singular, or: the upgrade added the column T.C to a table
   with no rows. It raises on a column that decision 3 rejects, so it can
   never describe one as accepted. The rehearsal prints its lines after the
   lines for the created tables.
5. This comparison does not read the type, default or constraints of an
   added column. compare_schemas checks the upgraded schema against a fresh
   one, line by line, after the comparison passes (ADR 0087).
6. The test that pinned a column added after the existing ones as a
   difference changes in the same commit as the code. It becomes a test for
   a column added before an existing one, which stays a difference, and a
   test for a dropped column is added. The tests are written first and run
   against main.

## Consequences

A rehearsal across a release that adds a column can finish. Every row of
the table is still compared on every column it had before the upgrade.

A later migration that fills an added column with values that differ, or
that adds a column anywhere but after the existing ones, makes the
rehearsal fail and name the table.

## Alternatives Considered

- **Keep a list of the expected new columns in the script.** Rejected, for
  the reason ADR 0110 rejected a list of tables: it would change with every
  such migration, and a stale list would fail a correct run or pass a wrong
  one.
- **Compare only the columns that existed before and ignore the rest.**
  Rejected. A backfill that wrote wrong values into an added column would
  pass unseen.
- **Check the value of an added column against its default in the
  catalog.** Rejected. It needs a catalog query next to the export and
  repeats what the schema comparison already checks. Decision 3 together
  with the schema comparison covers it.

Not claimed: safe to expose.

## How to Verify

```bash
pytest -q tests/scripts/test_upgrade_rehearsal_compare.py \
  tests/scripts/test_upgrade_rehearsal_sequence.py
```

## Progress

2027-01-01. Written before any code. The rehearsal from v0.8.0 to c3b4ffa
applied migrations 11 to 14 and stopped at the comparison, naming
public.jobs: columns changed, the list after the upgrade ending in
version. Nothing was tagged.

Not claimed: safe to expose.

2027-01-01. Built and tested. A new helper, _added_column_names, returns
the columns after every column a table had before the upgrade, or None for
any other change to the list. compare_snapshots names a table whose list
changed otherwise as before, names an added column that holds more than
one value, and then compares the rows on the columns from before.
added_columns(before, after) writes one line for each accepted column and
raises on a rejected one, and main() prints its lines after the lines for
the created tables.

Tests. The compare file went from 15 to 29 tests and the sequence file
from 8 to 11. The test that pinned a column added after the existing ones
as a difference became a test for a column added before an existing one,
and a test for a dropped column was added. Both pass on main and stay
differences. Run against an untouched worktree of main at c3b4ffa, the two
files gave 15 failed, 25 passed: 5 on assertions, because main named the
added column as a changed column list, 8 because added_columns did not
exist, and 2 because main raised the error the rehearsal raised,
public.jobs: columns changed from ['id'] to ['id', 'version']. With the
fix the two files give 40 passed, and every test_upgrade_rehearsal file
gives 308 passed in 8.48s. ruff, run with no cache, and mypy are clean.

Mutation check. Nine breaks of scripts/upgrade_rehearsal.py were run
against every test_upgrade_rehearsal file, and each failed exactly the
expected tests:

- the column lists compared as sets, so a column inserted before an
  existing one passes: 1
- the rows skipped when a column was added: 2
- compare_snapshots allowing two values in an added column: 1
- added_columns allowing two values: 1
- a null not shown as null: 2
- one row not counted in the singular: 4
- the added lines not printed by main(): 2
- added_columns reading the tables the upgrade created: 4
- a table with no rows not given its own line: 1

That is 18 failing cases. No break survived, and the script was restored
byte for byte after each.

Not claimed: safe to expose.

2027-01-01. Status changed to Accepted. The real upgrade rehearsal ran
from v0.8.0 to c3b4ffa, the commit whose rehearsal had stopped, with the
script from 2719d5f, and passed in 72 seconds. It applied
migrations 11 to 14 and printed: "the upgrade changed nothing in 10 tables", "the upgrade added the column public.jobs.version, holding '0' in 1 row". The
tables it reported as created were: public.scenario_runs. It printed "the upgraded schema matches a fresh one (808 lines)",
"the seeded worker still held the job with the seeded command", and that the new API served the seeded node, worker and
job. The run left nothing behind, as its own check requires.

Not claimed: safe to expose.
