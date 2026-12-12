import { describe, expect, it } from "vitest";

import { formatUtc, isValidMoment } from "./format";

describe("formatUtc", () => {
  it.each([
    ["2026-12-12T04:56:51.515063Z", "2026-12-12 04:56:51 UTC"],
    ["2027-01-02T03:04:05Z", "2027-01-02 03:04:05 UTC"],
  ])("writes %s to the second, in UTC", (iso, expected) => {
    expect(formatUtc(iso)).toBe(expected);
  });
});

describe("isValidMoment", () => {
  it.each(["2026-12-12T04:56:51Z", "2026-12-12T04:56:51.515063Z"])("accepts %s", (iso) => {
    expect(isValidMoment(iso)).toBe(true);
  });

  it.each(["", "not a date", "2026-13-45T00:00:00Z"])("refuses %j", (iso) => {
    expect(isValidMoment(iso)).toBe(false);
  });
});

describe("isValidMoment holds the rule of the schema", () => {
  it.each(["2026-02-30T00:00:00Z", "2026", "2026-12-12", "2026-12-12T04:56:51+03:00"])("refuses %j", (text) => {
    expect(isValidMoment(text)).toBe(false);
  });
});
