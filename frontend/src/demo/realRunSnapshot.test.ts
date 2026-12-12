import { describe, expect, it } from "vitest";

import { realRunSnapshot as snapshot } from "./fixtures/realRunSnapshot";

const at = (value: string): number => Date.parse(value);

describe("the recorded snapshot", () => {
  it("has the parts of the snapshot and nothing else", () => {
    expect(Object.keys(snapshot)).toEqual([
      "run",
      "job",
      "events",
      "reclaims",
      "refusals",
      "nodes",
      "workers",
      "read_at",
    ]);
  });

  it("holds the rows of one run", () => {
    expect(snapshot.events).toHaveLength(10);
    expect(snapshot.reclaims).toHaveLength(1);
    expect(snapshot.refusals).toHaveLength(1);
    expect(snapshot.nodes).toHaveLength(2);
    expect(snapshot.workers).toHaveLength(2);
  });

  it("ties every row of the run to the run", () => {
    const { run, job } = snapshot;

    expect(job.id).toBe(run.job_id);
    expect(snapshot.events.every((event) => event.aggregate_id === run.job_id)).toBe(true);
    expect(snapshot.reclaims.every((row) => row.lease_id === run.lease_id)).toBe(true);
    expect(snapshot.refusals.every((row) => row.lease_id === run.lease_id)).toBe(true);
  });

  it("puts the moments of the run in order, and the read after the record", () => {
    const { run } = snapshot;
    const moments = [
      run.job_created_at,
      run.lease_acquired_at,
      run.last_renewed_at,
      run.lease_expires_at,
      run.reclaimed_at,
      run.second_lease_acquired_at,
      run.completed_at,
      run.refused_at,
      run.recorded_at,
    ].map(at);

    expect(moments).toEqual([...moments].sort((a, b) => a - b));
    expect(at(snapshot.read_at)).toBeGreaterThan(at(run.recorded_at));
  });

  it("shows the refusal after the job had completed", () => {
    expect(snapshot.job.status).toBe("COMPLETED");
    expect(at(snapshot.run.refused_at)).toBeGreaterThan(at(snapshot.run.completed_at));
  });

  it("says nothing of a tenant, of usage or of a key", () => {
    const text = JSON.stringify(snapshot).toLowerCase();

    for (const word of ["tenant", "usage", "utilization", "api_key"]) {
      expect(text).not.toContain(word);
    }
  });
});
