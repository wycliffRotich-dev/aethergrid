// @vitest-environment node
import { describe, expect, it } from "vitest";

import { checkDemoSource, type RuleId } from "./demoBoundary";

interface Violating {
  name: string;
  file: string;
  code: string;
  rule: RuleId;
}

const VIOLATIONS: Violating[] = [
  { name: "imports from the app api folder", file: "src/demo/Page.tsx", code: 'import { fetchNodes } from "../api/dashboard";', rule: "import" },
  { name: "imports from app hooks through a deeper path", file: "src/demo/components/Panel.tsx", code: 'import { useThing } from "../../hooks/useThing";', rule: "import" },
  { name: "imports an unlisted package", file: "src/demo/Page.tsx", code: 'import axios from "axios";', rule: "import" },
  { name: "imports a node builtin", file: "src/demo/Page.tsx", code: 'import { readFileSync } from "node:fs";', rule: "import" },
  { name: "re-exports from outside the demo", file: "src/demo/Page.tsx", code: 'export { thing } from "../lib/thing";', rule: "import" },
  { name: "imports a test library in a non-test file", file: "src/demo/Page.tsx", code: 'import { vi } from "vitest";', rule: "import" },
  { name: "uses require", file: "src/demo/Page.tsx", code: 'const zod = require("zod");', rule: "dynamic-import" },
  { name: "uses a dynamic import", file: "src/demo/Page.tsx", code: 'export const load = () => import("zod");', rule: "dynamic-import" },
  { name: "calls fetch outside the client", file: "src/demo/Page.tsx", code: 'void fetch("/x");', rule: "network" },
  { name: "calls window.fetch", file: "src/demo/Page.tsx", code: 'void window.fetch("/x");', rule: "network" },
  { name: "opens an XMLHttpRequest", file: "src/demo/Page.tsx", code: "const r = new XMLHttpRequest();", rule: "network" },
  { name: "opens a WebSocket", file: "src/demo/Page.tsx", code: 'const s = new WebSocket("wss://x");', rule: "network" },
  { name: "opens an EventSource", file: "src/demo/Page.tsx", code: 'const s = new EventSource("/x");', rule: "network" },
  { name: "sends a beacon", file: "src/demo/Page.tsx", code: 'navigator.sendBeacon("/x");', rule: "network" },
  { name: "calls fetch in a test other than the client test", file: "src/demo/schemas.test.ts", code: 'void fetch("/x");', rule: "network" },
  { name: "reaches a global through a computed name", file: "src/demo/Page.tsx", code: 'const f = globalThis["fe" + "tch"];', rule: "global-indirection" },
  { name: "uses localStorage", file: "src/demo/Page.tsx", code: 'localStorage.setItem("k", "v");', rule: "storage" },
  { name: "uses sessionStorage", file: "src/demo/Page.tsx", code: "sessionStorage.clear();", rule: "storage" },
  { name: "uses indexedDB", file: "src/demo/Page.tsx", code: 'indexedDB.open("db");', rule: "storage" },
  { name: "writes document.cookie", file: "src/demo/Page.tsx", code: 'document.cookie = "a=b";', rule: "storage" },
  { name: "uses window.localStorage", file: "src/demo/Page.tsx", code: 'window.localStorage.getItem("k");', rule: "storage" },
  { name: "assigns innerHTML", file: "src/demo/Page.tsx", code: 'document.body.innerHTML = "<p>x</p>";', rule: "injection" },
  { name: "calls insertAdjacentHTML", file: "src/demo/Page.tsx", code: 'el.insertAdjacentHTML("beforeend", html);', rule: "injection" },
  { name: "sets dangerouslySetInnerHTML", file: "src/demo/Page.tsx", code: 'export const A = () => <div dangerouslySetInnerHTML={{ __html: "x" }} />;', rule: "injection" },
  { name: "calls eval", file: "src/demo/Page.tsx", code: 'eval("1 + 1");', rule: "injection" },
  { name: "builds code with new Function", file: "src/demo/Page.tsx", code: 'const f = new Function("return 1");', rule: "injection" },
  { name: "passes a string to setTimeout", file: "src/demo/Page.tsx", code: 'setTimeout("tick()", 10);', rule: "injection" },
  { name: "calls document.write", file: "src/demo/Page.tsx", code: 'document.write("x");', rule: "injection" },
  { name: "uses the clipboard outside its helper", file: "src/demo/Page.tsx", code: 'navigator.clipboard.writeText("x");', rule: "clipboard" },
  { name: "sets an Authorization header", file: "src/demo/Page.tsx", code: 'headers.set("Authorization", token);', rule: "credential" },
  { name: "sets an X-API-Key header", file: "src/demo/Page.tsx", code: 'const h = { "X-API-Key": key };', rule: "credential" },
  { name: "builds a Bearer value", file: "src/demo/Page.tsx", code: "const h = `Bearer ${token}`;", rule: "credential" },
];

interface Clean {
  name: string;
  file: string;
  code: string;
}

const CLEAN: Clean[] = [
  { name: "the client may call fetch", file: "src/demo/client.ts", code: "export const get = (url: string) => fetch(url);" },
  { name: "the client test may stub fetch", file: "src/demo/client.test.ts", code: 'import { vi } from "vitest";\nglobalThis.fetch = vi.fn();' },
  { name: "the clipboard helper may use the clipboard", file: "src/demo/copyText.ts", code: "export const copyText = (t: string) => navigator.clipboard.writeText(t);" },
  {
    name: "allowed imports pass",
    file: "src/demo/components/Panel.tsx",
    code: [
      'import { useState } from "react";',
      'import { createRoot } from "react-dom/client";',
      'import { z } from "zod";',
      'import type { Run } from "../schemas";',
      'import { realRunSnapshot } from "../fixtures/realRunSnapshot";',
      'import "../demo.css";',
    ].join("\n"),
  },
  {
    name: "words and properties that only look dangerous pass",
    file: "src/demo/Page.tsx",
    code: [
      "// fetch, localStorage and innerHTML named in a comment",
      "const api = { fetch: 1, cookie: 2 };",
      "export const n = api.fetch + api.cookie;",
      "export const A = () => <p>fetch the lease, never innerHTML</p>;",
    ].join("\n"),
  },
  { name: "a test file may import the test libraries", file: "src/demo/schemas.test.ts", code: 'import { describe, expect, it } from "vitest";\nimport { render } from "@testing-library/react";' },
  { name: "ordinary text passes", file: "src/demo/Page.tsx", code: 'export const body = "Worker does not own an active lease.";' },
];

describe("demo boundary checker", () => {
  it.each(VIOLATIONS)("flags: $name", ({ file, code, rule }) => {
    const rules = checkDemoSource(file, code).map((v) => v.rule);
    expect(rules).toContain(rule);
  });

  it.each(CLEAN)("allows: $name", ({ file, code }) => {
    expect(checkDemoSource(file, code)).toEqual([]);
  });

  it("reports the line of a violation", () => {
    const found = checkDemoSource("src/demo/Page.tsx", "const a = 1;\nlocalStorage.clear();");
    expect(found.map((v) => v.line)).toEqual([2]);
  });
});

const sources = import.meta.glob<string>("../demo/**/*.{ts,tsx}", {
  query: "?raw",
  import: "default",
  eager: true,
});
const demoFiles = Object.entries(sources).map(([key, text]) => ({
  file: key.replace("../demo/", "src/demo/"),
  text,
}));

describe("the real src/demo tree", () => {
  it("is found, so the scan below cannot pass on an empty glob", () => {
    expect(demoFiles.some((f) => f.file === "src/demo/fixtures/realRunSnapshot.ts")).toBe(true);
  });

  it("obeys the boundary in every file", () => {
    const report = demoFiles
      .map(({ file, text }) => ({ file, violations: checkDemoSource(file, text) }))
      .filter((entry) => entry.violations.length > 0);
    expect(report).toEqual([]);
  });
});
