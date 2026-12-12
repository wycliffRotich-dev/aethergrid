import { cleanup, render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { App } from "./App";
import type { LoadFailure, LoadResult } from "./client";
import { realRunSnapshot } from "./fixtures/realRunSnapshot";

afterEach(cleanup);

const show = (result: Promise<LoadResult>) => render(<App result={result} />).container;
const says = (page: HTMLElement, line: string) => waitFor(() => expect(page.textContent).toContain(line));

describe("the page", () => {
  it("says it is reading while the request is open", async () => {
    await says(show(new Promise<LoadResult>(() => undefined)), "Reading the record.");
  });

  it("shows the header of the recorded run", async () => {
    const page = show(
      Promise.resolve({ ok: true, snapshot: realRunSnapshot, fetchedAt: "2027-01-02T03:04:05.000Z" }),
    );
    await says(page, "Recorded run \u2022 2026-12-12 04:56:51 UTC");
    expect(page.textContent).not.toContain("Reading the record.");
  });

  it("says when no run is recorded", async () => {
    const page = show(Promise.resolve({ ok: false, reason: "status", status: 404 }));
    await says(page, "No run is recorded.");
    expect(page.textContent).not.toContain("Recorded run");
  });

  it.each<[string, LoadFailure]>([
    ["a refused base URL", { ok: false, reason: "base-url" }],
    ["a network failure", { ok: false, reason: "network" }],
    ["a body of the wrong shape", { ok: false, reason: "shape" }],
    ["status 429", { ok: false, reason: "status", status: 429 }],
    ["status 503", { ok: false, reason: "status", status: 503 }],
  ])("says the record could not be read after %s", async (_name, failure) => {
    const page = show(Promise.resolve(failure));
    await says(page, "The record could not be read.");
    expect(page.textContent).not.toContain("Recorded run");
  });

  it("says the record could not be read when the load is rejected", async () => {
    const page = show(Promise.reject(new Error("rejected")));
    await says(page, "The record could not be read.");
    expect(page.textContent).not.toContain("Recorded run");
  });

  it("says the record could not be read when the time of the run is not a time", async () => {
    const snapshot = { ...realRunSnapshot, run: { ...realRunSnapshot.run, recorded_at: "not a time" } };
    const page = show(Promise.resolve({ ok: true, snapshot, fetchedAt: "2027-01-02T03:04:05.000Z" }));
    await says(page, "The record could not be read.");
    expect(page.textContent).not.toContain("Recorded run");
  });
});
