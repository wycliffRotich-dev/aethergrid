# ADR 0127: Try Another Node in the Same Tick When a Node Refuses a Job

## Status

Accepted

## Context

A node has one worker (ADR 0030), and best fit picks the node with the
least room left (ADR 0043). After a node takes a job it has less room,
so the next queued job is offered to the same node. Its only worker is
busy, so AssignWorkerService raises NoAvailableNodeError, and
SchedulerLoopService puts the job back in the queue for the next tick
(ADR 0027). The next tick does the same, so the job waits while another
node has an idle worker. With two empty 8 core nodes, each with one idle
worker, and two queued 2 core jobs, one tick on main started only one
job.

## Decision

When a node refuses a job, the loop keeps the existing undo: the job is
unscheduled, the node's capacity is released, both are saved and
JobUnscheduled is recorded. The refused node is then removed from the
candidate list for the rest of the tick, for every job, and the loop
asks Scheduler.select_node again with the nodes that are left. The
Scheduler still chooses the node (ADR 0018). A node is removed because
its single worker cannot take another job in this tick (ADR 0030). The
next tick reads all nodes again.

Each refusal removes one node, so the loop ends, and the number of
refusals in a tick is bounded by the number of nodes, not by the number
of queued jobs.

## Alternatives Considered

Filtering out nodes with no idle worker before select_node. It would
avoid allocating and then undoing on a busy node, and the matching
JobScheduled and JobUnscheduled pair. It was not chosen because the
Scheduler would then need worker state, which it does not have today
(ADR 0018), and the refusal path already exists, is tested, and is the
same path that handles a worker vanishing mid assignment (ADR 0027).
If refusals become frequent enough for the event pairs to matter, this
is the next step.

## Consequences

A job refused by a busy node is placed on an idle node in the same tick
instead of waiting a full tick. A crash mid loop leaves the same state
as before, because each refusal is undone and saved before the next
node is tried. Two schedulers are still prevented by ADR 0078.

## Not Claimed

That placement is optimal across jobs in one tick: the order of queued
jobs still decides which job reaches an idle node first.

## Progress

2026-12-28. Change by beware-infiniteloop in #560.
tests/application/test_scheduler_loop_busy_node.py failed 4 of its 5
tests against main and passed all 5 with the change. Keeping the
refused node in the candidate list made the loop never end: the test
run was killed by a 30 second timeout. Restored, all 5 pass.
