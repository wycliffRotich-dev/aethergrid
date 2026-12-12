import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { realRunSnapshot } from "./fixtures/realRunSnapshot";
import { Header } from "./Header";

afterEach(cleanup);

describe("the header", () => {
  const show = (recordedAt: string) => render(<Header recordedAt={recordedAt} />).container;

  it("shows the logo under the name of the project", () => {
    show(realRunSnapshot.run.recorded_at);
    expect(screen.queryByRole("img", { name: "AetherGrid" })).not.toBeNull();
  });

  it("names the subject and its record", () => {
    expect(show(realRunSnapshot.run.recorded_at).textContent).toContain("Lease fencing \u2022 ADR 0113");
  });

  it.each([
    [realRunSnapshot.run.recorded_at, "2026-12-12 04:56:51 UTC"],
    ["2027-01-02T03:04:05.5Z", "2027-01-02 03:04:05 UTC"],
  ])("shows the time of the record it is given, %s", (recordedAt, shown) => {
    expect(show(recordedAt).textContent).toContain(`Recorded run \u2022 ${shown}`);
  });
});
