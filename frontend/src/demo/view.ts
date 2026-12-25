import type { RunSnapshot } from "./schemas";

// What the panels draw, worked out from the record alone.
type Refusal = RunSnapshot["refusals"][number];
type Row = { id: string; at: string; event: string | null; refusal: Refusal | null };

export function viewOf({ run, job, reclaims, refusals, nodes, workers, events, read_at }: RunSnapshot) {
  const reclaim = reclaims[0];
  const refusal = refusals[0];
  const a = workers.find((w) => w.id === reclaim?.worker_id);
  const b = workers.find((w) => w.node_id === job.assigned_node_id && w.id !== a?.id);
  if (!reclaim || !refusal || !a || !b) return null;
  const start = Date.parse(run.job_created_at);
  const s = (iso: string) => (Date.parse(iso) - start) / 1000;
  const at = {
    acquired: s(run.lease_acquired_at),
    renewed: s(run.last_renewed_at),
    expires: s(run.lease_expires_at),
    reclaimed: s(run.reclaimed_at),
    second: s(run.second_lease_acquired_at),
    completed: s(run.completed_at),
    refused: s(run.refused_at),
  };
  return {
    a,
    b,
    refusal,
    at,
    axisEnd: Math.ceil((at.refused + 2) / 10) * 10,
    refusedAfterReclaim: at.refused > at.reclaimed,
    refusedAfterDone: job.status === "COMPLETED" && at.refused > at.completed && at.completed > at.reclaimed,
    // A refused call is part of the record of the run, so it is listed at
    // its time among the events rather than only in a panel of its own.
    rows: [
      ...events.map((e): Row => ({ id: e.id, at: e.occurred_at, event: e.event_type, refusal: null })),
      ...refusals.map((r): Row => ({ id: r.id, at: r.refused_at, event: null, refusal: r })),
    ].sort((x, y) => Date.parse(x.at) - Date.parse(y.at)),
    eventCount: events.length,
    refusalCount: refusals.length,
    // The workers are read when the record is read, which can be after
    // the run ended, so their status says when it was read.
    readAfterRun: Date.parse(read_at) > Date.parse(run.completed_at),
    cluster: nodes.map((node) => ({ node, worker: workers.find((w) => w.node_id === node.id) })),
    ranOn: nodes.find((node) => node.id === job.assigned_node_id)?.name ?? "",
  };
}
