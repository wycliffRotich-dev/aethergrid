import type { RunSnapshot } from "./schemas";

// What the panels draw, worked out from the record alone.
export function viewOf({ run, job, reclaims, refusals, nodes, workers, events }: RunSnapshot) {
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
    rows: [...events].sort((x, y) => Date.parse(x.occurred_at) - Date.parse(y.occurred_at)),
    cluster: nodes.map((node) => ({ node, worker: workers.find((w) => w.node_id === node.id) })),
    ranOn: nodes.find((node) => node.id === job.assigned_node_id)?.name ?? "",
  };
}
