import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { App } from "./App";
import { realRunSnapshot } from "./fixtures/realRunSnapshot";
import { Hero } from "./Hero";

afterEach(cleanup);

const heading = () => screen.queryByRole("heading", { level: 1 })?.textContent ?? "";

describe("the headline", () => {
  it("is the one heading of the page", () => {
    render(<Hero />);
    expect(heading()).toBe("Don\u2019t trust the worker.Verify the lease.");
  });

  it("is shown with a recorded run", async () => {
    const result = Promise.resolve({
      ok: true as const,
      snapshot: realRunSnapshot,
      fetchedAt: "2027-01-02T03:04:05.000Z",
    });
    render(<App result={result} />);
    await waitFor(() => expect(heading()).toContain("Verify the lease."));
  });
});
