import { describe, expect, it } from "vitest";

import { COPY } from "../demo/copy";

// The entry of the demo page (ADR 0117). These tests read files as text, so
// they live here and not in src/demo.

const htmlFiles = import.meta.glob<string>("../../demo.html", {
  query: "?raw",
  import: "default",
  eager: true,
});
const demoSources = import.meta.glob<string>("../demo/**/*.{ts,tsx}", {
  query: "?raw",
  import: "default",
  eager: true,
});

const page = Object.values(htmlFiles)[0] ?? "";

describe("demo.html", () => {
  it("is found, so the checks below cannot pass on an empty glob", () => {
    expect(Object.keys(htmlFiles)).toHaveLength(1);
    expect(page).not.toBe("");
  });

  it("loads one module script, the entry of the demo", () => {
    expect(page).not.toBe("");
    const scripts = [...page.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)];
    expect(scripts.map((m) => m[1])).toEqual([' type="module" src="/src/demo/main.tsx"']);
  });

  it("holds no inline script", () => {
    expect(page).not.toBe("");
    const scripts = [...page.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)];
    expect(scripts.map((m) => m[2])).toEqual([""]);
  });

  it("refers to no other host", () => {
    expect(page).not.toBe("");
    expect(page).not.toMatch(/(?:https?:)?\/\/[a-z0-9]/i);
  });

  it("holds no inline style", () => {
    expect(page).not.toBe("");
    expect(page).not.toMatch(/<style\b|\sstyle\s*=/i);
  });

  it("has the root element of the entry", () => {
    expect(page).toContain('<div id="root"></div>');
  });

  it("has a viewport meta", () => {
    expect(page).toMatch(/<meta name="viewport" content="width=device-width, initial-scale=1\.0"\s*\/?>/);
  });

  it("is titled with the name of the product from the copy deck", () => {
    expect(/<title>([^<]*)<\/title>/.exec(page)?.[1]).toBe(COPY.logoName);
  });
});

describe("the build variable", () => {
  it("is read in src/demo/main.tsx and in no other demo file", () => {
    const readers = Object.entries(demoSources)
      .filter(([, text]) => text.includes("import.meta.env"))
      .map(([key]) => key.replace("../demo/", "src/demo/"))
      .sort();
    expect(readers).toEqual(["src/demo/main.tsx"]);
  });
});
