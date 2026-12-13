// The step of the demo build that publishes the recorded response and the
// file of headers (ADR 0119).

export interface Emitted {
  type: "asset";
  fileName: string;
  source: string;
}

export interface PublishPlugin {
  name: string;
  generateBundle: (this: { emitFile: (file: Emitted) => string }) => void;
}

export function publishRecordedRun(snapshot: unknown, headers: string): PublishPlugin {
  if (typeof snapshot !== "object" || snapshot === null || Array.isArray(snapshot)) {
    throw new Error("The recorded response must be an object.");
  }
  if (headers.trim() === "") {
    throw new Error("The file of headers holds nothing.");
  }
  const response = JSON.stringify(snapshot);
  return {
    name: "aethergrid-demo-publish",
    generateBundle() {
      this.emitFile({ type: "asset", fileName: "public/run", source: response });
      this.emitFile({ type: "asset", fileName: "_headers", source: headers });
    },
  };
}

export interface RootPlugin {
  name: string;
  generateBundle: {
    order: "post";
    handler: (
      this: { emitFile: (file: Emitted) => string },
      options: unknown,
      bundle: Record<string, { type: "asset" | "chunk"; source?: string | Uint8Array }>,
    ) => void;
  };
}

export function serveAtRoot(): RootPlugin {
  return {
    name: "aethergrid-demo-root",
    generateBundle: {
      order: "post",
      // The host serves index.html at the root. demo.html stays the source,
      // because the console owns index.html.
      handler(_options, bundle) {
        const page = bundle["demo.html"];
        if (typeof page?.source !== "string") {
          throw new Error("The build holds no demo.html to serve at the root.");
        }
        this.emitFile({ type: "asset", fileName: "index.html", source: page.source });
        delete bundle["demo.html"];
      },
    },
  };
}
