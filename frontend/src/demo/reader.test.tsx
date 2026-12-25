import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { App } from "./App";
import { Dashboard } from "./Dashboard";
import { realRunSnapshot as real } from "./fixtures/realRunSnapshot";
import { Header } from "./Header";

// What a reader who is not an engineer can take from the page, and what
// each line rests on (ADR 0124).

afterEach(cleanup);

const rows = (snapshot = real) =>
  [...render(<Dashboard snapshot={snapshot} />).container.querySelectorAll('[aria-label="events"] li')];
const text = (snapshot = real) => render(<Dashboard snapshot={snapshot} />).container.textContent ?? "";

describe("the page for a reader", () => {
  it("says in plain words what the run shows, under the headline", async () => {
    const result = Promise.resolve({ ok: true as const, snapshot: real, fetchedAt: real.read_at });
    const { container } = render(<App result={result} />);
    await waitFor(() => expect(container.textContent).toContain("hands the job to another worker"));
    expect(container.textContent).toContain("only one worker\u2019s result is recorded");
  });

  it("puts the refused renew in the event record, at its time", () => {
    const listed = rows();
    expect(listed).toHaveLength(real.events.length + real.refusals.length);
    expect(listed.at(-2)?.textContent).toContain("JobCompleted");
    expect(listed.at(-1)?.textContent).toContain("renew refused, no_active_lease");
  });

  it("marks the refused row apart from the events", () => {
    const kinds = rows().map((li) => li.getAttribute("data-kind"));
    expect(kinds.filter((kind) => kind === "refusal")).toHaveLength(1);
    expect(kinds.filter((kind) => kind === "event")).toHaveLength(real.events.length);
  });

  it("counts the events and the refusals apart in the title", () => {
    expect(text()).toContain("Event record \u2022 10 events, 1 refusal");
  });

  it("says a worker status was read after the run only when it was", () => {
    expect(text()).toContain("worker OFFLINE after the run");
    cleanup();
    expect(text({ ...real, read_at: real.run.reclaimed_at })).not.toContain("after the run");
  });

  it("names the outcome reports as checked at the lease, with where to verify", () => {
    const { container } = render(<Dashboard snapshot={real} />);
    const title = [...container.querySelectorAll("h2")].find((h) => h.textContent === "Checked at the lease");
    const panel = title?.parentElement?.textContent ?? "";
    expect(panel).toContain("completed, failed or was cancelled names the lease as well");
    expect(panel).toContain("a refused report writes nothing");
    expect(panel).toContain("ADR 0036");
  });

  it("links the logo to the main site", () => {
    render(<Header recordedAt={real.run.recorded_at} />);
    const link = screen.getByRole("link", { name: "AetherGrid" });
    expect(link.getAttribute("href")).toBe("https://aethergrid.co.ke/");
  });
});
