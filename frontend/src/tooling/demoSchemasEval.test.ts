import { afterEach, beforeEach, describe, expect, it } from "vitest";

// The demo schemas must not construct functions from strings (ADR 0119).
// Every call to Function made while they load and parse is recorded.

const RealFunction = globalThis.Function;
let requests: unknown[][];

beforeEach(() => {
  requests = [];
  globalThis.Function = new Proxy(RealFunction, {
    apply(target, thisArg: unknown, args: unknown[]) {
      requests.push(args);
      return Reflect.apply(target, thisArg, args) as unknown;
    },
    construct(target, args: unknown[], newTarget) {
      requests.push(args);
      return Reflect.construct(target, args, newTarget) as object;
    },
  });
});

afterEach(() => {
  globalThis.Function = RealFunction;
});

describe("demo schemas", () => {
  it("load and parse without constructing functions from strings", async () => {
    const { runSnapshotSchema } = await import("../demo/schemas");
    const { realRunSnapshot } = await import("../demo/fixtures/realRunSnapshot");
    const result = runSnapshotSchema.safeParse(realRunSnapshot);
    expect(result.success).toBe(true);
    expect(requests).toEqual([]);
  });
});
