import { describe, expect, it } from "vitest";

import { realRun } from "./fixtures/realRun";
import {
  eventSchema,
  jobSchema,
  leaseSchema,
  nodeSchema,
  parseRefusalBody,
  reclaimSchema,
  refusalSchema,
  runSchema,
  scenarioRunSchema,
  workerSchema,
} from "./schemas";

interface Schema {
  safeParse: (value: unknown) => { success: boolean };
}
type Row = Record<string, unknown>;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const STAMP = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$/;

// The real run ends with no active lease, so the leases route has no row to read.
// This row is built from ADR 0098 decision 2, using real ids and times.
const syntheticLease: Row = {
  id: realRun.events[0].id,
  worker_id: realRun.workers[0].id,
  job_id: realRun.jobs[0].id,
  acquired_at: realRun["lease-reclaims"][0].lease_acquired_at,
  expires_at: realRun["lease-reclaims"][0].lease_expires_at,
};

// From PublicJobResponse and PublicWorkerResponse in
// app/presentation/public/responses.py: these may be null.
const NULLABLE: Record<string, string[]> = {
  jobs: ["assigned_node_id", "started_at", "completed_at", "execution_timeout_seconds"],
  workers: ["running_job_id"],
};

const CASES: { route: string; schema: Schema; row: Row }[] = [
  { route: "nodes", schema: nodeSchema, row: { ...realRun.nodes[0] } },
  { route: "jobs", schema: jobSchema, row: { ...realRun.jobs[0] } },
  { route: "workers", schema: workerSchema, row: { ...realRun.workers[0] } },
  { route: "events", schema: eventSchema, row: { ...realRun.events[0] } },
  { route: "lease-reclaims", schema: reclaimSchema, row: { ...realRun["lease-reclaims"][0] } },
  { route: "lease-refusals", schema: refusalSchema, row: { ...realRun["lease-refusals"][0] } },
  { route: "scenario-runs", schema: scenarioRunSchema, row: { ...realRun["scenario-runs"][0] } },
  { route: "leases (synthetic row, ADR 0098 decision 2)", schema: leaseSchema, row: syntheticLease },
];

const without = (row: Row, key: string): Row => {
  const copy = { ...row };
  delete copy[key];
  return copy;
};

const mismatch = (value: unknown): unknown => (typeof value === "string" ? 42 : "not-the-right-type");

describe.each(CASES)("$route", ({ route, schema, row }) => {
  it("accepts the row as the route returned it", () => {
    expect(schema.safeParse(row).success).toBe(true);
  });

  it("rejects a private column", () => {
    expect(schema.safeParse({ ...row, tenant_id: "x" }).success).toBe(false);
  });

  it("rejects a row with any field missing", () => {
    const accepted = Object.keys(row).filter((key) => schema.safeParse(without(row, key)).success);
    expect(accepted).toEqual([]);
  });

  it("rejects a wrong type, or a null where a value always exists, in any field", () => {
    const nullable = NULLABLE[route] ?? [];
    const accepted = Object.keys(row).filter((key) => {
      const wrongs = nullable.includes(key) ? [mismatch(row[key])] : [mismatch(row[key]), null];
      return wrongs.some((wrong) => schema.safeParse({ ...row, [key]: wrong }).success);
    });
    expect(accepted).toEqual([]);
  });

  it("rejects a malformed id or a time that is not UTC", () => {
    const accepted: string[] = [];
    let checked = 0;
    for (const [key, value] of Object.entries(row)) {
      if (typeof value !== "string") continue;
      const bad = UUID.test(value) ? "not-a-uuid" : STAMP.test(value) ? "2026-12-10T09:36:48+03:00" : null;
      if (bad === null) continue;
      checked += 1;
      if (schema.safeParse({ ...row, [key]: bad }).success) accepted.push(key);
    }
    expect(checked).toBeGreaterThan(0);
    expect(accepted).toEqual([]);
  });
});

describe("fields the route may return as null", () => {
  it("accepts a job that has not started: no node and no times", () => {
    const row = { ...realRun.jobs[0], assigned_node_id: null, started_at: null, completed_at: null };
    expect(jobSchema.safeParse(row).success).toBe(true);
  });

  it("accepts a worker that is running a job", () => {
    const row = { ...realRun.workers[1], running_job_id: realRun.jobs[0].id };
    expect(workerSchema.safeParse(row).success).toBe(true);
  });

  it("accepts a job with no execution timeout", () => {
    const row = { ...realRun.jobs[0], execution_timeout_seconds: null };
    expect(jobSchema.safeParse(row).success).toBe(true);
  });
});

describe("the whole run", () => {
  it("accepts the recorded run", () => {
    expect(runSchema.safeParse(realRun).success).toBe(true);
  });

  it("rejects a route that is not one of the eight", () => {
    expect(runSchema.safeParse({ ...realRun, tenants: [] }).success).toBe(false);
  });

  it("rejects a run with a route missing", () => {
    expect(runSchema.safeParse(without({ ...realRun }, "jobs")).success).toBe(false);
  });
});

describe("the recorded run agrees with itself", () => {
  const run = realRun["scenario-runs"][0];
  const reclaim = realRun["lease-reclaims"][0];
  const refusal = realRun["lease-refusals"][0];

  it("names the same job, lease and moments on every route", () => {
    expect(run.job_id).toBe(realRun.jobs[0].id);
    expect(run.lease_id).toBe(reclaim.lease_id);
    expect(run.lease_id).toBe(refusal.lease_id);
    expect(run.lease_acquired_at).toBe(reclaim.lease_acquired_at);
    expect(run.lease_expires_at).toBe(reclaim.lease_expires_at);
    expect(run.reclaimed_at).toBe(reclaim.reclaimed_at);
    expect(run.refused_at).toBe(refusal.refused_at);
    expect(run.job_created_at).toBe(realRun.events[0].occurred_at);
    expect(run.second_lease_acquired_at).toBe(realRun.events[6].occurred_at);
    expect(run.completed_at).toBe(realRun.events[9].occurred_at);
  });

  it("puts the eight moments in order", () => {
    const moments = [
      run.job_created_at,
      run.lease_acquired_at,
      run.last_renewed_at,
      run.lease_expires_at,
      run.reclaimed_at,
      run.second_lease_acquired_at,
      run.completed_at,
      run.refused_at,
    ].map((moment) => Date.parse(moment));
    expect(moments).toEqual([...moments].sort((a, b) => a - b));
    expect(new Set(moments).size).toBe(moments.length);
  });

  it("stores a 409 body that names the worker the refusal row names", () => {
    expect(run.stale_renew_status).toBe(409);
    expect(run.stale_renew_body).toBe(`{"detail":"Worker '${refusal.worker_id}' does not own an active lease."}`);
  });
});

describe("parseRefusalBody", () => {
  const stored = realRun["scenario-runs"][0].stale_renew_body;

  it("returns the detail of the stored body", () => {
    const worker = realRun["lease-refusals"][0].worker_id;
    expect(parseRefusalBody(stored)).toEqual({ detail: `Worker '${worker}' does not own an active lease.` });
  });

  it.each([
    ["a second key", '{"detail":"x","error":"stale_lease"}'],
    ["a detail that is not a string", '{"detail":409}'],
    ["a JSON array", '["x"]'],
    ["text that is not JSON", "Conflict"],
  ])("returns null for %s", (_name, text) => {
    expect(parseRefusalBody(text)).toBeNull();
  });
});
