import { cleanup, render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { App } from "./App";
import { Dashboard } from "./Dashboard";
import { realRunSnapshot as real } from "./fixtures/realRunSnapshot";
import { viewOf } from "./view";

afterEach(cleanup);
const text = (snapshot = real) => render(<Dashboard snapshot={snapshot} />).container.textContent ?? "";

describe("the dashboard", () => {
  it("shows every panel", () => {
    const page = text();
    for (const title of ["The run, on one clock", "The refusal, as stored", "Cluster and job", "Event record", "Checked at the lease"]) {
      expect(page).toContain(title);
    }
  });

  it("names both workers from the record", () => {
    const page = text();
    expect(page).toContain("c7f5536c");
    expect(page).toContain("ed395bb8");
  });

  it("shows the worker status the record holds", () => {
    expect(text()).not.toContain("IDLE");
    cleanup();
    const workers = real.workers.map((worker) => ({ ...worker, status: "IDLE" }));
    expect(text({ ...real, workers })).toContain("IDLE");
  });

  it("lists the events oldest first", () => {
    const { container } = render(<Dashboard snapshot={real} />);
    const rows = [...container.querySelectorAll('[aria-label="events"] li')].map((li) => li.textContent);
    expect(rows).toHaveLength(real.events.length + real.refusals.length);
    expect(rows[0]).toContain("JobCreated");
    expect(rows.at(-2)).toContain("JobCompleted");
  });

  it("ends the axis just past the refusal", () => {
    const view = viewOf(real);
    expect(view?.axisEnd).toBe(70);
    expect(view?.at.refused ?? 0).toBeCloseTo(67.86, 1);
  });

  it("says the job was complete only when the record shows it", () => {
    expect(text()).toContain("already complete");
    cleanup();
    const run = { ...real.run, refused_at: real.run.reclaimed_at };
    expect(text({ ...real, run })).not.toContain("already complete");
  });

  it("is on the page with a recorded run", async () => {
    const result = Promise.resolve({ ok: true as const, snapshot: real, fetchedAt: real.read_at });
    const { container } = render(<App result={result} />);
    await waitFor(() => expect(container.textContent).toContain("Event record"));
  });

  it("holds no block about what the run does not show", () => {
    expect(text()).not.toContain("does not show");
  });

  it("no longer names the database of the run", () => {
    expect(text()).not.toContain("scratch");
  });

  it("says what is checked at the lease, inside its own panel", () => {
    const { container } = render(<Dashboard snapshot={real} />);
    const title = [...container.querySelectorAll("h2")].find((h) => h.textContent === "Checked at the lease");
    const panel = title?.parentElement?.textContent ?? "";
    expect(panel).not.toBe("");
    for (const line of [
      "each name the lease the worker expects to hold",
      "no_active_lease",
      "lease_not_current",
      "ADR 0113",
      "GET /public/run",
    ]) {
      expect(panel).toContain(line);
    }
  });
});
