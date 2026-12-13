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
const faviconFiles = import.meta.glob("../demo/assets/favicon.ico");

// The page is read with an HTML parser, as a browser reads it.
const scriptsOf = (html: string) => [...new DOMParser().parseFromString(html, "text/html").querySelectorAll("script")];

describe("the script check", () => {
  it.each([
    "<script>x()</script >",
    "<script>x()</script\n>",
    '<script>x()</script data-a="1">',
    "<script>x()",
  ])("counts a second script written as %j", (second) => {
    const altered = page.replace("</body>", `${second}</body>`);
    expect(altered).not.toBe(page);
    expect(scriptsOf(altered)).toHaveLength(2);
  });
});

describe("demo.html", () => {
  it("is found, so the checks below cannot pass on an empty glob", () => {
    expect(Object.keys(htmlFiles)).toHaveLength(1);
    expect(page).not.toBe("");
  });

  it("loads one module script, the entry of the demo", () => {
    expect(page).not.toBe("");
    const scripts = scriptsOf(page);
    expect(scripts.map((s) => [...s.attributes].map((a) => `${a.name}=${a.value}`))).toEqual([
      ["type=module", "src=/src/demo/main.tsx"],
    ]);
  });

  it("holds no inline script", () => {
    expect(page).not.toBe("");
    const scripts = scriptsOf(page);
    expect(scripts.map((s) => s.textContent)).toEqual([""]);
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

describe("the favicon", () => {
  it("is linked once, from the assets of the demo", () => {
    const icons = [...new DOMParser().parseFromString(page, "text/html").querySelectorAll('link[rel~="icon"]')];
    expect(icons.map((link) => [link.getAttribute("href"), link.getAttribute("sizes")])).toEqual([
      ["/src/demo/assets/favicon.ico", "any"],
    ]);
  });

  it("is a file of the assets of the demo", () => {
    expect(Object.keys(faviconFiles)).toEqual(["../demo/assets/favicon.ico"]);
  });
});
