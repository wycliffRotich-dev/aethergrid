import { readFileSync } from "node:fs";

import react from "@vitejs/plugin-react";
import autoprefixer from "autoprefixer";
import tailwindcss from "tailwindcss";
import { defineConfig } from "vite";

import { realRunSnapshot } from "./src/demo/fixtures/realRunSnapshot.ts";
import { originOf } from "./src/demo/origin.ts";
import { requireOrigin } from "./src/tooling/demoOrigin.ts";
import { publishRecordedRun, serveAtRoot } from "./src/tooling/demoPublish.ts";

// The build of the demo page (ADR 0117). It has its own entry, its own
// output directory and its own style files, so the console is not touched.
export const DEMO_ENV_PREFIX = "AETHERGRID_DEMO_";
export const DEMO_OUT_DIR = "dist-demo";
export const DEMO_DEV_PORT = 5174;

const headers = readFileSync(new URL("demo.headers", import.meta.url), "utf8");

export default defineConfig({
  plugins: [react(), requireOrigin(originOf), publishRecordedRun(realRunSnapshot, headers), serveAtRoot()],
  publicDir: false,
  envPrefix: DEMO_ENV_PREFIX,
  css: {
    postcss: {
      plugins: [tailwindcss("./tailwind.demo.config.js"), autoprefixer()],
    },
  },
  server: {
    host: "127.0.0.1",
    port: DEMO_DEV_PORT,
    strictPort: true,
  },
  build: {
    outDir: DEMO_OUT_DIR,
    emptyOutDir: true,
    rolldownOptions: {
      input: "demo.html",
    },
  },
});
