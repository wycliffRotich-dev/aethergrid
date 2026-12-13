import { describe, expect, it } from "vitest";

// The file of headers of the demo page (ADR 0119, decision 5). The tests pin
// the directives that matter. The file holds the values.

const files = import.meta.glob<string>("../../demo.headers", {
  query: "?raw",
  import: "default",
  eager: true,
});
const text = Object.values(files)[0] ?? "";
const lines = text.split("\n");
const rules = lines.filter((line) => line.trim() !== "" && !line.startsWith("#"));

const header = (name: string): string => {
  const hit = lines.find((line) => line.toLowerCase().startsWith(`  ${name.toLowerCase()}:`));
  return hit === undefined ? "" : hit.slice(hit.indexOf(":") + 1).trim();
};

const directives = (): Map<string, string[]> => {
  const out = new Map<string, string[]>();
  for (const part of header("Content-Security-Policy").split(";")) {
    const [name, ...sources] = part.trim().split(/\s+/);
    if (name !== undefined && name !== "") out.set(name, sources);
  }
  return out;
};

describe("demo.headers", () => {
  it("is found, so the checks below cannot pass on an empty glob", () => {
    expect(Object.keys(files)).toHaveLength(1);
    expect(text).not.toBe("");
  });

  it("has one rule, for every path", () => {
    expect(rules[0]).toBe("/*");
    expect(rules.filter((line) => !line.startsWith(" "))).toEqual(["/*"]);
  });

  it("writes each header on an indented line", () => {
    expect(rules.length).toBeGreaterThan(1);
    const attached = rules.slice(1).filter((line) => line !== "  ! Access-Control-Allow-Origin");
    expect(attached.every((line) => /^ {2}[A-Za-z-]+: \S.*$/.test(line))).toBe(true);
  });

  it.each<[string, string[]]>([
    ["default-src", ["'none'"]],
    ["script-src", ["'self'"]],
    ["style-src", ["'self'"]],
    ["img-src", ["'self'"]],
    ["connect-src", ["'self'"]],
    ["base-uri", ["'none'"]],
    ["form-action", ["'none'"]],
    ["frame-ancestors", ["'none'"]],
    ["object-src", ["'none'"]],
  ])("allows %s only %j", (name, sources) => {
    expect(directives().get(name)).toEqual(sources);
  });

  it("upgrades insecure requests", () => {
    expect(directives().has("upgrade-insecure-requests")).toBe(true);
  });

  it("holds no source that widens the policy", () => {
    const policy = header("Content-Security-Policy");
    expect(policy.length).toBeGreaterThan(0);
    for (const token of ["'unsafe-inline'", "'unsafe-eval'", "'unsafe-hashes'", "*", "data:", "blob:", "http:", "https:"]) {
      expect(policy).not.toContain(token);
    }
  });

  it.each([
    ["X-Content-Type-Options", "nosniff"],
    ["Referrer-Policy", "no-referrer"],
    ["Cross-Origin-Opener-Policy", "same-origin"],
    ["Cross-Origin-Resource-Policy", "same-origin"],
  ])("sets %s to %s", (name, value) => {
    expect(header(name)).toBe(value);
  });

  it("requires a secure connection for a year or more, for this host only", () => {
    const found = /^max-age=(\d+)$/.exec(header("Strict-Transport-Security"));
    expect(found).not.toBeNull();
    expect(Number(found?.[1] ?? 0)).toBeGreaterThanOrEqual(31536000);
  });

  it("switches off the browser features the page does not use", () => {
    const policy = header("Permissions-Policy");
    for (const feature of ["camera=()", "microphone=()", "geolocation=()", "payment=()", "usb=()"]) {
      expect(policy).toContain(feature);
    }
  });

  it("allows no other origin to read the page", () => {
    // The host adds this header by default, so the file has to detach it.
    const named = rules.filter((line) => line.toLowerCase().includes("access-control-allow-origin"));
    expect(named).toEqual(["  ! Access-Control-Allow-Origin"]);
  });

  it("is plain ASCII, with no tab and no carriage return", () => {
    expect(/^[\x20-\x7e\n]*$/.test(text)).toBe(true);
  });
});
