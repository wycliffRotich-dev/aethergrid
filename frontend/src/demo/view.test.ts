import { describe, expect, it } from "vitest";

import { realRunSnapshot as real } from "./fixtures/realRunSnapshot";
import { viewOf } from "./view";

describe("viewOf", () => {
  it("is null when the record holds no reclaim", () => {
    expect(viewOf({ ...real, reclaims: [] })).toBeNull();
  });
  it("is null when the record holds no refusal", () => {
    expect(viewOf({ ...real, refusals: [] })).toBeNull();
  });
  it("is null when the workers are missing", () => {
    expect(viewOf({ ...real, workers: [] })).toBeNull();
  });
  it("calls the refusal late only when it came after the reclaim", () => {
    expect(viewOf(real)?.refusedAfterReclaim).toBe(true);
    const run = { ...real.run, refused_at: real.run.reclaimed_at };
    expect(viewOf({ ...real, run })?.refusedAfterReclaim).toBe(false);
  });
  it("calls the job complete only when the job is completed", () => {
    expect(viewOf(real)?.refusedAfterDone).toBe(true);
    const job = { ...real.job, status: "FAILED" };
    expect(viewOf({ ...real, job })?.refusedAfterDone).toBe(false);
  });
  it("sorts the events oldest first whatever order they arrive in", () => {
    const flipped = viewOf({ ...real, events: [...real.events].reverse() });
    expect(flipped?.rows.map((e) => e.id)).toEqual(viewOf(real)?.rows.map((e) => e.id));
  });
});
