// Strict schemas for what the demo reads from GET /public/run (ADR 0098, ADR 0116).
// Every object is strict: a field the schema does not name fails the parse, so a
// column that is added to a route later never reaches the page unseen.
//
// The three allocated_* fields of a node are returned by the real route although
// ADR 0098 does not list them. Text fields such as status and event_type are not
// closed lists: another recorded run may hold values this one does not.

import { z } from "zod";

// Parsers are not built from strings (ADR 0119). Keep this above the
// first schema.
z.config({ jitless: true });

const id = z.uuid();
export const moment = z.iso.datetime();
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

// The whole answer of GET /public/run (ADR 0116). It holds no list of leases.
export const runSnapshotSchema = z.strictObject({
  run: scenarioRunSchema,
  job: jobSchema,
  events: z.array(eventSchema),
  reclaims: z.array(reclaimSchema),
  refusals: z.array(refusalSchema),
  nodes: z.array(nodeSchema),
  workers: z.array(workerSchema),
  read_at: moment,
});

export type RunSnapshot = z.infer<typeof runSnapshotSchema>;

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
