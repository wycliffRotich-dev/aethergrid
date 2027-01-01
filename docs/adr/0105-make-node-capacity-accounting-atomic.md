# ADR 0105: Make Node Capacity Accounting Atomic

## Status

Accepted. Landed in #674 (269be25) and released in v0.9.0.

Related: ADR 0064, ADR 0092, ADR 0093, ADR 0114 and ADR 0127.

## Context

The scheduler, outcome reporting, the worker loop and reclaim_job each
read a node, change its available figures and save the whole row. Two of
them acting on one node at the same time can overwrite each other. ADR
0092 and ADR 0093 both name this. ADR 0093 fixed the heartbeat by writing
only the heartbeat time, and left the remaining writers open.

The dangerous direction is allocation. The scheduler reads a snapshot of
available nodes, picks one, subtracts the job's resources in memory and
saves the whole row. Two writers can both read the same available figures
and both save, over-committing the node. The advisory lock (ADR 0078)
narrows this to a failover window but does not close it.

ADR 0093's Alternatives Considered named the fix: make every node write
a delta. It was deferred for its own ADR, which this is.

## Decision

1. NodeRepository gains allocate(node_id, tenant_id, requirements). It
   subtracts the requirements from available in one conditional update,
   which applies only when every requested dimension is still available.
   It returns True when the allocation applied, and False otherwise.
2. NodeRepository gains release(node_id, tenant_id, requirements). It
   adds the requirements back in one update, capped at the node's total
   capacity. It returns True when the release applied, and False
   otherwise.
3. A node in another tenant, or no node at all, returns False and leaves
   the row untouched, matching record_heartbeat and every other scoped
   method.
4. The scheduler allocates through the repository method. When it
   returns False, the scheduler drops that node for the rest of the
   tick and chooses again from the nodes that are left, the same way
   it treats a node with no idle worker (ADR 0127). The job stays
   QUEUED only when no node is left. After a successful allocate it
   re-reads that node into its in-tick snapshot, so later jobs in the
   same tick see the remaining capacity. Outcome reporting, the worker
   loop and reclaim_job release through the repository method.
5. All three backends implement both methods, and the shared contract
   tests them on each.

## Consequences

- Two writers can no longer over-commit a node: the conditional update
  fails when the capacity is gone.
- A release is a single atomic add, capped at capacity, so it cannot
  write a stale figure over a concurrent allocation.
- When the chosen node was allocated between the snapshot and the
  update, the scheduler tries the next node in the same tick. A job is
  left for the next tick only when every remaining node refuses it.
- The scheduler no longer saves the node row, so its snapshot cannot
  be written back over a concurrent allocation.

## Not Claimed

- That the domain Node.allocate and Node.release methods are removed.
  They remain for the domain layer and its tests; the application no
  longer uses them for persistence.
- That two schedulers can never schedule the same job. The unique lease
  constraints remain the backstop for job ownership; this ADR closes the
  capacity over-commit only.

## Alternatives Considered

- **Keep the read, change and save, and add a version check.** Rejected.
  A version check turns a lost update into a retry; the delta update
  removes the lost update and reads nothing first.
- **Derive a node's available capacity from its assigned jobs.** Not
  rejected, only deferred. It is a larger change and does not by itself
  make the individual write atomic.

## How to Verify

```bash
pytest -q tests/infrastructure/repositories/test_in_memory_node_repository_contract.py tests/infrastructure/repositories/test_sqlite_node_repository_contract.py tests/infrastructure/repositories/test_postgres_node_repository_contract.py tests/application/test_scheduler_loop_service.py
```

All of them pass. The concurrent test runs on all three backends. On
SQLite every statement goes through one connection lock (ADR 0114), and
the conditional update is one statement, so it is atomic there too.

## Progress

2026-11-16. The contract tests for allocate and release were written to
specify the two deltas, then the review asked for a concurrent proof, a
scheduler refused-allocate test, a snapshot test and a rule-parity test.
The concurrent test starts eight threads against a node with room for
four and asserts exactly four succeed on Postgres and in-memory; the
in-memory repository now holds a lock so its check-then-allocate is
atomic too. The scheduler refreshes the node it allocated into the
in-tick snapshot, and the rule-parity test checks allocate and release
against the domain methods. The full suite passes against Postgres (see
the run note). ruff and mypy are clean.

2026-12-28. Rebased onto main and landed as a re-commit with the
contributor as co-author. Three changes came with the rebase. The
scheduler's refused-allocate path now drops the node and chooses again
in the same tick, following ADR 0127, which changed the same loop. A new
test, in which node A refuses and node B has room, checks that A is
tried first and the job lands on B; breaking that path by hand, so that a
refusal gives up the job for the tick, makes the test fail. The merge
also kept main's whole-row node save in the scheduler, which would have
written the stale snapshot back over the atomic allocate, and it was
removed. The concurrent test no longer skips on SQLite, because ADR 0114
serializes every statement on the shared connection, and it passes on
all three backends with exactly four of eight allocations succeeding.
Against main's code, 32 of the 93 tests in the scheduler and node
contract files fail. On this branch all 93 pass, and 806 pass across
tests/architecture, tests/application and the node contract tests on
all three backends, including Postgres. ruff and mypy are clean.

2027-01-01. Status changed to Accepted. The atomic allocate and release landed in #674 (269be25). The change is in
v0.9.0, released on 2027-01-01 at 93f63f9.
