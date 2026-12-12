import { describe, expect, it } from "vitest";

import { LEFT, SPAN, ticksOf, xOf } from "./geometry";

describe("the timeline geometry", () => {
  it("puts the start of the axis at its left edge", () => {
    expect(xOf(0, 70)).toBe(LEFT);
  });
  it("puts the end of the axis at its right edge", () => {
    expect(xOf(70, 70)).toBe(LEFT + SPAN);
  });
  it("puts the middle of the axis in the middle", () => {
    expect(xOf(35, 70)).toBe(LEFT + SPAN / 2);
  });
  it("keeps a later time to the right of an earlier one", () => {
    expect(xOf(67.86, 70)).toBeGreaterThan(xOf(60, 70));
    expect(xOf(67.86, 70)).toBeLessThan(xOf(70, 70));
  });
  it("has a tick every ten seconds up to the end", () => {
    expect(ticksOf(70)).toEqual([0, 10, 20, 30, 40, 50, 60, 70]);
  });
  it("has two ticks on the shortest axis", () => {
    expect(ticksOf(10)).toEqual([0, 10]);
  });
});
