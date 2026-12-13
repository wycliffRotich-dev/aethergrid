import { describe, expect, it } from "vitest";

import { COPY } from "./copy";

const BANNED = [
  /proven safe/i,
  /live demo/i,
  /\busage\b/i,
  /utili[sz]ation/i,
  /renew or release/i,
  /only after its lease has expired/i,
];

describe("the copy deck", () => {
  const lines = Object.values(COPY);

  it("has lines", () => {
    expect(lines.length).toBeGreaterThan(0);
  });

  it("holds no refused phrase", () => {
    expect(lines.length).toBeGreaterThan(0);
    expect(lines.filter((line) => BANNED.some((phrase) => phrase.test(line)))).toEqual([]);
  });

  it("says the figures are read from a recorded response", () => {
    expect(COPY.summary).toContain("read from a recorded response of GET /public/run");
  });

  it("does not describe the figures as read live", () => {
    expect(lines.filter((line) => /\blive\b|read from GET/i.test(line))).toEqual([]);
  });
});
