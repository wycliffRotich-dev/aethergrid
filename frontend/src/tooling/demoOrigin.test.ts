import { describe, expect, it } from "vitest";

import { originOf } from "../demo/origin";
import { checkBuildOrigin, DEMO_ORIGIN_VARIABLE, requireOrigin } from "./demoOrigin";

// A build of the demo without an origin the page accepts fails (ADR 0125).
// Without this, the build succeeds and the page it makes can only say that
// the record could not be read.

describe("checkBuildOrigin", () => {
  it.each([
    ["missing", undefined],
    ["not a string", 42],
    ["empty", ""],
    ["not a URL", "demo.aethergrid.co.ke"],
    ["plain http on a public host", "http://demo.aethergrid.co.ke"],
    ["a path", "https://demo.aethergrid.co.ke/app"],
    ["credentials", "https://user:pass@demo.aethergrid.co.ke"],
    ["a query", "https://demo.aethergrid.co.ke/?a=1"],
    ["a fragment", "https://demo.aethergrid.co.ke/#top"],
  ])("refuses a value that is %s", (_why, value) => {
    expect(() => checkBuildOrigin(value, originOf)).toThrow(DEMO_ORIGIN_VARIABLE);
  });

  it.each([
    ["https://demo.aethergrid.co.ke", "https://demo.aethergrid.co.ke"],
    ["https://demo.aethergrid.co.ke/", "https://demo.aethergrid.co.ke"],
    ["http://127.0.0.1:4173", "http://127.0.0.1:4173"],
  ])("accepts %s as the origin %s", (value, origin) => {
    expect(checkBuildOrigin(value, originOf)).toBe(origin);
  });
});

describe("requireOrigin", () => {
  it("checks the variable the page reads", () => {
    expect(DEMO_ORIGIN_VARIABLE).toBe("AETHERGRID_DEMO_API_ORIGIN");
  });

  it("runs on a build and not on the dev server", () => {
    expect(requireOrigin(originOf).apply).toBe("build");
  });

  it("stops a build whose env holds no origin", () => {
    expect(() => requireOrigin(originOf).configResolved({ env: {} })).toThrow(DEMO_ORIGIN_VARIABLE);
  });

  it("lets a build with an accepted origin go on", () => {
    const env = { AETHERGRID_DEMO_API_ORIGIN: "https://demo.aethergrid.co.ke" };
    expect(() => requireOrigin(originOf).configResolved({ env })).not.toThrow();
  });
});
