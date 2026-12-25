import { describe, expect, it } from "vitest";

// The build of the demo page (ADR 0117). These tests read the files of the
// build as text, so they live here and not in src/demo. They show that the
// settings are declared. A real build shows that Vite honours them.

const configFiles = import.meta.glob<string>("../../vite.demo.config.ts", {
  query: "?raw",
  import: "default",
  eager: true,
});
const tailwindFiles = import.meta.glob<string>("../../tailwind.demo.config.js", {
  query: "?raw",
  import: "default",
  eager: true,
});
const tsconfigNodeFiles = import.meta.glob<string>("../../tsconfig.node.json", {
  query: "?raw",
  import: "default",
  eager: true,
});
const packageFiles = import.meta.glob<string>("../../package.json", {
  query: "?raw",
  import: "default",
  eager: true,
});
const eslintFiles = import.meta.glob<string>("../../eslint.config.js", {
  query: "?raw",
  import: "default",
  eager: true,
});
const cssFiles = import.meta.glob<string>("../demo/demo.css", {
  query: "?raw",
  import: "default",
  eager: true,
});
const mainFiles = import.meta.glob<string>("../demo/main.tsx", {
  query: "?raw",
  import: "default",
  eager: true,
});

const first = (files: Record<string, string>): string => Object.values(files)[0] ?? "";

const config = first(configFiles);
const tailwind = first(tailwindFiles);
const tsconfigNode = first(tsconfigNodeFiles);
const eslint = first(eslintFiles);
const css = first(cssFiles);
const main = first(mainFiles);
const scripts = (JSON.parse(first(packageFiles)) as { scripts: Record<string, string> }).scripts;

describe("vite.demo.config.ts", () => {
  it("is found, so the checks below cannot pass on an empty glob", () => {
    expect(Object.keys(configFiles)).toHaveLength(1);
  });

  it("names its three constants", () => {
    expect(config).toContain('export const DEMO_ENV_PREFIX = "AETHERGRID_DEMO_";');
    expect(config).toContain('export const DEMO_OUT_DIR = "dist-demo";');
    expect(config).toContain("export const DEMO_DEV_PORT = 5174;");
  });

  it("uses the prefix constant as its only env prefix", () => {
    expect(config).toMatch(/envPrefix:\s*DEMO_ENV_PREFIX\b/);
    expect(config.match(/envPrefix/g)).toEqual(["envPrefix"]);
  });

  it("has no public directory", () => {
    expect(config).toMatch(/publicDir:\s*false\b/);
  });

  it("binds the dev server to loopback at a fixed port", () => {
    expect(config).toMatch(/host:\s*"127\.0\.0\.1"/);
    expect(config).toMatch(/port:\s*DEMO_DEV_PORT\b/);
    expect(config).toMatch(/strictPort:\s*true\b/);
  });

  it("builds demo.html into its own directory", () => {
    expect(config).toMatch(/outDir:\s*DEMO_OUT_DIR\b/);
    expect(config).toMatch(/input:\s*"demo\.html"/);
  });

  it("lists its own PostCSS plugins and its own Tailwind file", () => {
    expect(config).toMatch(/postcss:\s*\{/);
    expect(config).toContain("tailwind.demo.config.js");
  });
});

describe("tailwind.demo.config.js", () => {
  it("is found, so the check below cannot pass on an empty glob", () => {
    expect(Object.keys(tailwindFiles)).toHaveLength(1);
  });

  it("scans demo.html and src/demo and nothing else", () => {
    expect(tailwind).toMatch(/content:\s*\[\s*"\.\/demo\.html",\s*"\.\/src\/demo\/\*\*\/\*\.\{ts,tsx\}",?\s*\]/);
    expect(tailwind).not.toContain("./index.html");
  });
});

describe("the other files of the build", () => {
  it("has tsconfig.node.json check the demo configuration", () => {
    expect(tsconfigNode).toMatch(/"include":\s*\[[^\]]*"vite\.demo\.config\.ts"[^\]]*\]/);
    expect(tsconfigNode).toContain('"vite.config.ts"');
  });

  it("has a dev script for the demo", () => {
    expect(scripts["dev:demo"]).toBe("vite --config vite.demo.config.ts");
  });

  it("has a build script for the demo that type-checks first", () => {
    expect(scripts["build:demo"]).toBe("tsc -b && vite build --config vite.demo.config.ts");
  });

  it("has ESLint ignore the output directory of the demo", () => {
    expect(eslint).toMatch(/globalIgnores\(\[[^\]]*'dist-demo'/);
  });
});

describe("the stylesheet of the demo", () => {
  it("is found, so the checks below cannot pass on an empty glob", () => {
    expect(Object.keys(cssFiles)).toHaveLength(1);
  });

  it("holds the three Tailwind layers", () => {
    expect(css).toContain("@tailwind base;");
    expect(css).toContain("@tailwind components;");
    expect(css).toContain("@tailwind utilities;");
  });

  it("is imported by main.tsx", () => {
    expect(main).toContain('import "./demo.css";');
  });
});

describe("the build variable", () => {
  it("starts with the prefix of the demo configuration", () => {
    const prefix = /export const DEMO_ENV_PREFIX = "([^"]*)";/.exec(config)?.[1];
    const name = /import\.meta\.env\.([A-Z0-9_]+)/.exec(main)?.[1];
    expect(prefix).toBe("AETHERGRID_DEMO_");
    expect(name).toBe("AETHERGRID_DEMO_API_ORIGIN");
    expect(prefix !== undefined && name?.startsWith(prefix) === true).toBe(true);
  });
});

describe("the look of the page", () => {
  it("is a dark page", () => {
    expect(css).toContain("color-scheme: dark;");
  });
});

const appSource =
  Object.values(
    import.meta.glob<string>("../demo/App.tsx", { query: "?raw", import: "default", eager: true }),
  )[0] ?? "";

describe("the width of the page", () => {
  it("is not capped", () => {
    expect(appSource).not.toBe("");
    expect(appSource).not.toMatch(/max-w-/);
  });
});

describe("the publishing step of the build", () => {
  it("uses the publishing step of the demo", () => {
    expect(config).toMatch(/import \{ publishRecordedRun, serveAtRoot \} from "\.\/src\/tooling\/demoPublish\.ts";/);
    expect(config).toMatch(/plugins:\s*\[[^\]]*publishRecordedRun\(/);
  });

  it("gives it the recorded run", () => {
    expect(config).toContain('import { realRunSnapshot } from "./src/demo/fixtures/realRunSnapshot.ts";');
  });

  it("gives it the file of headers", () => {
    expect(config).toContain('"demo.headers"');
  });
});

describe("the root of the published page", () => {
  it("uses the step that serves the page at the root", () => {
    expect(config).toMatch(/plugins:\s*\[[^\]]*serveAtRoot\(\)/);
  });
});

const clientSource =
  Object.values(
    import.meta.glob<string>("../demo/client.ts", { query: "?raw", import: "default", eager: true }),
  )[0] ?? "";

describe("the origin of a build", () => {
  it("is required by the build (ADR 0125)", () => {
    expect(config).toContain('import { originOf } from "./src/demo/origin.ts";');
    expect(config).toContain('import { requireOrigin } from "./src/tooling/demoOrigin.ts";');
    expect(config).toMatch(/plugins:\s*\[[^\]]*requireOrigin\(originOf\)/);
  });

  it("follows the one rule the client follows", () => {
    expect(clientSource).not.toBe("");
    expect(clientSource).toContain('import { originOf } from "./origin";');
    expect(clientSource).not.toMatch(/function originOf/);
  });
});
