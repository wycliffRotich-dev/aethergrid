import { describe, expect, it } from "vitest";

import { realRunSnapshot } from "../demo/fixtures/realRunSnapshot";
import { publishRecordedRun, serveAtRoot, type Emitted, type PublishPlugin, type RootPlugin } from "./demoPublish";

const HEADERS = "/*\n  X-Content-Type-Options: nosniff\n";

const emittedBy = (plugin: PublishPlugin): Emitted[] => {
  const emitted: Emitted[] = [];
  plugin.generateBundle.call({
    emitFile: (file) => {
      emitted.push(file);
      return "id";
    },
  });
  return emitted;
};

const sourceOf = (files: Emitted[], name: string): string | undefined =>
  files.find((file) => file.fileName === name)?.source;

describe("the publishing step of the demo build", () => {
  it("is named for the demo", () => {
    expect(publishRecordedRun(realRunSnapshot, HEADERS).name).toBe("aethergrid-demo-publish");
  });

  it("publishes the recorded response at public/run", () => {
    const source = sourceOf(emittedBy(publishRecordedRun(realRunSnapshot, HEADERS)), "public/run");
    expect(source).toBe(JSON.stringify(realRunSnapshot));
    expect(JSON.parse(source ?? "null")).toEqual(realRunSnapshot);
  });

  it("publishes the file of headers as _headers, as written", () => {
    expect(sourceOf(emittedBy(publishRecordedRun(realRunSnapshot, HEADERS)), "_headers")).toBe(HEADERS);
  });

  it("publishes these two files and nothing else", () => {
    const files = emittedBy(publishRecordedRun(realRunSnapshot, HEADERS));
    expect(files.map((file) => file.fileName).sort()).toEqual(["_headers", "public/run"]);
    expect(files.every((file) => file.type === "asset")).toBe(true);
  });

  it.each(["", "   ", "\n\n"])("refuses headers that hold nothing: %j", (headers) => {
    expect(() => publishRecordedRun(realRunSnapshot, headers)).toThrow();
  });

  it.each<[string, unknown]>([
    ["null", null],
    ["a list", []],
    ["a string", "run"],
    ["a number", 1],
  ])("refuses a recorded response that is %s", (_name, value) => {
    expect(() => publishRecordedRun(value, HEADERS)).toThrow();
  });
});

type Bundle = Parameters<RootPlugin["generateBundle"]["handler"]>[1];

const movedBy = (bundle: Bundle): Emitted[] => {
  const emitted: Emitted[] = [];
  const context = {
    emitFile: (file: Emitted) => {
      emitted.push(file);
      return "id";
    },
  };
  serveAtRoot().generateBundle.handler.call(context, {}, bundle);
  return emitted;
};

describe("the step that serves the page at the root", () => {
  it("runs after Vite has written the page", () => {
    expect(serveAtRoot().generateBundle.order).toBe("post");
  });

  it("publishes demo.html as index.html and drops demo.html", () => {
    const bundle: Bundle = { "demo.html": { type: "asset", source: "<p>page</p>" } };
    expect(movedBy(bundle)).toEqual([{ type: "asset", fileName: "index.html", source: "<p>page</p>" }]);
    expect(Object.keys(bundle)).toEqual([]);
  });

  it("fails the build when there is no page", () => {
    expect(() => movedBy({})).toThrow();
  });
});
