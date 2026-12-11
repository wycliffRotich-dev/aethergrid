// Strict schemas for the eight public routes the demo reads (ADR 0098, ADR 0114).
// Every object is strict: a field the schema does not name fails the parse, so a
// column that is added to a route later never reaches the page unseen.
//
// The three allocated_* fields of a node are returned by the real route although
// ADR 0098 does not list them. Text fields such as status and event_type are not
// closed lists: another recorded run may hold values this one does not.

import { z } from "zod";

const id = z.uuid();
const moment = z.iso.datetime();
const count = z.int();
const text = z.string().min(1);

export const nodeSchema = z.strictObject({
  id,
  name: text,
  capacity_cpu_cores: count,
  capacity_memory_mib: count,
  capacity_vram_mib: count,
  available_cpu_cores: count,
  available_memory_mib: count,
  available_vram_mib: count,
  allocated_cpu_cores: count,
  allocated_memory_mib: count,
  allocated_vram_mib: count,
  last_seen_at: moment,
  draining: z.boolean(),
});

export const jobSchema = z.strictObject({
  id,
  cpu_cores: count,
  memory_mib: count,
  vram_mib: count,
  priority: count,
  max_retries: count,
  retry_count: count,
  status: text,
  assigned_node_id: id.nullable(),
  submitted_at: moment,
  started_at: moment.nullable(),
  completed_at: moment.nullable(),
  execution_timeout_seconds: z.number().nullable(),
});

export const workerSchema = z.strictObject({
  id,
  node_id: id,
  status: text,
  running_job_id: id.nullable(),
  last_seen_at: moment,
});

export const leaseSchema = z.strictObject({
  id,
  worker_id: id,
  job_id: id,
  acquired_at: moment,
  expires_at: moment,
});

export const eventSchema = z.strictObject({
  id,
  aggregate_id: id,
  aggregate_type: text,
  event_type: text,
  occurred_at: moment,
});

export const reclaimSchema = z.strictObject({
  id,
  lease_id: id,
  worker_id: id,
  job_id: id,
  lease_acquired_at: moment,
  lease_expires_at: moment,
  reclaimed_at: moment,
  recovered_by: text,
});

export const refusalSchema = z.strictObject({
  id,
  lease_id: id,
  worker_id: id,
  job_id: id,
  operation: text,
  reason: text,
  refused_at: moment,
});

export const scenarioRunSchema = z.strictObject({
  id,
  job_id: id,
  lease_id: id,
  lease_length_seconds: count,
  job_created_at: moment,
  lease_acquired_at: moment,
  last_renewed_at: moment,
  lease_expires_at: moment,
  reclaimed_at: moment,
  second_lease_acquired_at: moment,
  completed_at: moment,
  refused_at: moment,
  stale_renew_status: count,
  stale_renew_body: z.string(),
  recorded_at: moment,
});

export const runSchema = z.strictObject({
  nodes: z.array(nodeSchema),
  jobs: z.array(jobSchema),
  workers: z.array(workerSchema),
  leases: z.array(leaseSchema),
  events: z.array(eventSchema),
  "lease-reclaims": z.array(reclaimSchema),
  "lease-refusals": z.array(refusalSchema),
  "scenario-runs": z.array(scenarioRunSchema),
});

export type Run = z.infer<typeof runSchema>;
export type ScenarioRun = z.infer<typeof scenarioRunSchema>;

export interface RefusalBody {
  detail: string;
}

const refusalBodySchema = z.strictObject({ detail: z.string() });

// The body is stored exactly as the API returned it. It is shown only when it
// holds a single key, detail, with a string in it.
export function parseRefusalBody(body: string): RefusalBody | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(body);
  } catch {
    return null;
  }
  const result = refusalBodySchema.safeParse(parsed);
  return result.success ? { detail: result.data.detail } : null;
}
