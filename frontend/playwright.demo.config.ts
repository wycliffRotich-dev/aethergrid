import { defineConfig } from "@playwright/test";

// The browser check of the demo page (ADR 0126). Without DEMO_URL it serves
// the build in dist-demo, and the spec answers the page's read of its record
// with the built file. With DEMO_URL it loads that address and intercepts
// nothing: the check of the published page. The console suite in e2e/ has
// its own configuration and does not run this one.
const live = process.env.DEMO_URL;
const PORT = 4179;

export default defineConfig({
  testDir: "./e2e-demo",
  fullyParallel: false,
  retries: 0,
  workers: 1,
  reporter: "list",
  expect: { timeout: 15_000 },
  use: {
    baseURL: live ?? `http://127.0.0.1:${PORT}`,
    trace: "retain-on-failure",
  },
  webServer: live
    ? undefined
    : {
        command: `npx vite preview --config vite.demo.config.ts --host 127.0.0.1 --port ${PORT} --strictPort`,
        url: `http://127.0.0.1:${PORT}`,
        reuseExistingServer: false,
        timeout: 30_000,
      },
});
