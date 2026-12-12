import { describe, expect, it } from "vitest";

import { realRunSnapshot } from "./fixtures/realRunSnapshot";
import {
  eventSchema,
  jobSchema,
  nodeSchema,
  parseRefusalBody,
  reclaimSchema,
  refusalSchema,
  runSnapshotSchema,
  scenarioRunSchema,
  workerSchema,
} from "./schemas";

interface Schema {
  safeParse: (value: unknown) => { success: boolean };
}
type Row = Record<string, unknown>;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const STAMP = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$/;

// From PublicJobResponse and PublicWorkerResponse in
// app/presentation/public/responses.py: these may be null.
const NULLABLE: Record<string, string[]> = {
  job: ["assigned_node_id", "started_at", "completed_at", "execution_timeout_seconds"],
  workers: ["running_job_id"],
};

const CASES: { part: string; schema: Schema; row: Row }[] = [
  { part: "run", schema: scenarioRunSchema, row: { ...realRunSnapshot.run } },
  { part: "job", schema: jobSchema, row: { ...realRunSnapshot.job } },
  { part: "events", schema: eventSchema, row: { ...realRunSnapshot.events[0] } },
  { part: "reclaims", schema: reclaimSchema, row: { ...realRunSnapshot.reclaims[0] } },
  { part: "refusals", schema: refusalSchema, row: { ...realRunSnapshot.refusals[0] } },
  { part: "nodes", schema: nodeSchema, row: { ...realRunSnapshot.nodes[0] } },
  { part: "workers", schema: workerSchema, row: { ...realRunSnapshot.workers[0] } },
];

const without = (row: Row, key: string): Row => {
  const copy = { ...row };
  delete copy[key];
  return copy;
};

const mismatch = (value: unknown): unknown => (typeof value === "string" ? 42 : "not-the-right-type");

describe.each(CASES)("$part", ({ part, schema, row }) => {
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
    const nullable = NULLABLE[part] ?? [];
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
    const row = { ...realRunSnapshot.job, assigned_node_id: null, started_at: null, completed_at: null };
    expect(jobSchema.safeParse(row).success).toBe(true);
  });

  it("accepts a worker that is running a job", () => {
    const row = { ...realRunSnapshot.workers[1], running_job_id: realRunSnapshot.job.id };
    expect(workerSchema.safeParse(row).success).toBe(true);
  });

  it("accepts a job with no execution timeout", () => {
    const row = { ...realRunSnapshot.job, execution_timeout_seconds: null };
    expect(jobSchema.safeParse(row).success).toBe(true);
  });
});

describe("the whole snapshot", () => {
  const whole: Row = { ...realRunSnapshot };
  const accepts = (value: unknown): boolean => runSnapshotSchema.safeParse(value).success;

  it("accepts the recorded snapshot", () => {
    expect(accepts(whole)).toBe(true);
  });

  it.each(["leases", "tenants"])("rejects the extra part %s", (key) => {
    expect(accepts(whole)).toBe(true);
    expect(accepts({ ...whole, [key]: [] })).toBe(false);
  });

  it("rejects a snapshot with any part missing", () => {
    expect(accepts(whole)).toBe(true);
    expect(Object.keys(whole).filter((key) => accepts(without(whole, key)))).toEqual([]);
  });

  it("rejects a private column inside any part", () => {
    expect(accepts(whole)).toBe(true);
    const accepted = CASES.filter(({ part, row }) => {
      const leaked = { ...row, tenant_id: "x" };
      const value = Array.isArray(whole[part]) ? [leaked] : leaked;
      return accepts({ ...whole, [part]: value });
    });
    expect(accepted.map(({ part }) => part)).toEqual([]);
  });

  it("rejects a part that is null, or a list where one row belongs and the reverse", () => {
    expect(accepts(whole)).toBe(true);
    const accepted = CASES.filter(({ part, row }) => {
      const swapped = Array.isArray(whole[part]) ? row : [row];
      return [swapped, null].some((wrong) => accepts({ ...whole, [part]: wrong }));
    });
    expect(accepted.map(({ part }) => part)).toEqual([]);
  });

  it("rejects a time of read that is not UTC", () => {
    expect(accepts(whole)).toBe(true);
    for (const wrong of ["2026-12-12T09:00:00+03:00", 42, null]) {
      expect(accepts({ ...whole, read_at: wrong })).toBe(false);
    }
  });
});

describe("the recorded run agrees with itself", () => {
  const { run, job, events } = realRunSnapshot;
  const reclaim = realRunSnapshot.reclaims[0];
  const refusal = realRunSnapshot.refusals[0];
  const timesOf = (type: string): string[] =>
    events.filter((event) => event.event_type === type).map((event) => event.occurred_at);

  it("names the same job, lease and moments in every part", () => {
    expect(run.job_id).toBe(job.id);
    expect(run.lease_id).toBe(reclaim.lease_id);
    expect(run.lease_id).toBe(refusal.lease_id);
    expect(run.lease_acquired_at).toBe(reclaim.lease_acquired_at);
    expect(run.lease_expires_at).toBe(reclaim.lease_expires_at);
    expect(run.reclaimed_at).toBe(reclaim.reclaimed_at);
    expect(run.refused_at).toBe(refusal.refused_at);
    expect(timesOf("JobCreated")).toEqual([run.job_created_at]);
    expect(timesOf("LeaseAcquired")).toContain(run.second_lease_acquired_at);
    expect(timesOf("JobCompleted")).toEqual([run.completed_at]);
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
  const stored = realRunSnapshot.run.stale_renew_body;

  it("returns the detail of the stored body", () => {
    const worker = realRunSnapshot.refusals[0].worker_id;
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
