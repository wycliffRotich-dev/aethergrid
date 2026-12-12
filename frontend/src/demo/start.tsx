import { StrictMode } from "react";
import { createRoot, type Root } from "react-dom/client";

import { App } from "./App";
import { loadRun, type LoadOptions, type LoadResult } from "./client";

// The entry of the demo page (ADR 0117, decision 2). The load starts here,
// once, outside React, so one view is one request. An origin that is missing
// or empty goes to loadRun as an empty string, which refuses it before any
// request is made.
export function start(host: HTMLElement, origin: string | undefined, options: LoadOptions = {}): Root {
  const result: Promise<LoadResult> = loadRun(origin ?? "", options);
  const root = createRoot(host);
  root.render(
    <StrictMode>
      <App result={result} />
    </StrictMode>,
  );
  return root;
}
