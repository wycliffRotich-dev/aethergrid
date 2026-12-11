// @vitest-environment node
import { describe, expect, it } from "vitest";

import { loadRun, MAX_BODY_BYTES, ROUTES, type FetchLike } from "./client";
import { realRun } from "./fixtures/realRun";

const BASE = "https://demo.example";
const NOW = new Date("2026-12-11T10:00:00.000Z");
const MARKER = "SECRET-BODY-TEXT";

interface Call {
  url: string;
  init: RequestInit;
}

const json = (body: unknown, status = 200): Response => new Response(JSON.stringify(body), { status });

function fakeFetch(overrides: Record<string, () => Response | Promise<Response>> = {}) {
  const calls: Call[] = [];
  const doFetch: FetchLike = async (url, init) => {
    calls.push({ url, init });
    const route = url.split("/public/")[1] ?? "";
    const override = overrides[route];
    if (override) return override();
    return json(realRun[route as keyof typeof realRun]);
  };
  return { calls, doFetch };
}

const load = (base: string, doFetch: FetchLike) => loadRun(base, { fetch: doFetch, now: () => NOW });

describe("the requests", () => {
  it("asks for each of the eight routes exactly once", async () => {
    const { calls, doFetch } = fakeFetch();
    await load(BASE, doFetch);
    expect(calls.map((c) => c.url).sort()).toEqual(ROUTES.map((r) => `${BASE}/public/${r}`).sort());
  });

  it("sends a plain GET with no credentials, no headers, no body and a time limit", async () => {
    const { calls, doFetch } = fakeFetch();
    await load(BASE, doFetch);
    expect(calls).toHaveLength(8);
    for (const { init } of calls) {
      expect(init.method).toBe("GET");
      expect(init.credentials).toBe("omit");
      expect(init.redirect).toBe("error");
      expect(init.cache).toBe("no-store");
      expect(init.referrerPolicy).toBe("no-referrer");
      expect(init.headers).toBeUndefined();
      expect(init.body).toBeUndefined();
      expect(init.signal).toBeInstanceOf(AbortSignal);
    }
  });

  it("does not double the slash when the base ends with one", async () => {
    const { calls, doFetch } = fakeFetch();
    await load(`${BASE}/`, doFetch);
    expect(calls.map((c) => c.url)).toContain(`${BASE}/public/nodes`);
    expect(calls.every((c) => !c.url.includes("//public"))).toBe(true);
  });
});

describe("the base URL", () => {
  it.each([
    "",
    "not a url",
    "javascript:alert(1)",
    "ftp://x.example",
    "https://user:pw@x.example",
    "http://example.com",
    "https://x.example/?a=1",
    "https://x.example/#h",
    "https://x.example/api",
  ])("refuses %j without sending anything", async (base) => {
    const { calls, doFetch } = fakeFetch();
    expect(await load(base, doFetch)).toEqual({ ok: false, reason: "base-url" });
    expect(calls).toHaveLength(0);
  });

  it.each(["http://127.0.0.1:8000", "http://localhost:8000"])("accepts the local address %s", async (base) => {
    const { doFetch } = fakeFetch();
    expect((await load(base, doFetch)).ok).toBe(true);
  });
});

describe("the result", () => {
  it("returns the parsed run and the time it was read", async () => {
    const { doFetch } = fakeFetch();
    expect(await load(BASE, doFetch)).toEqual({ ok: true, run: realRun, fetchedAt: NOW.toISOString() });
  });

  it("reports a refused status and does not retry it", async () => {
    const { calls, doFetch } = fakeFetch({ leases: () => json({}, 429) });
    expect(await load(BASE, doFetch)).toEqual({ ok: false, reason: "status", route: "leases", status: 429 });
    expect(calls).toHaveLength(8);
  });

  it("reports the route whose request failed", async () => {
    const { doFetch } = fakeFetch({
      jobs: () => {
        throw new Error("offline");
      },
    });
    expect(await load(BASE, doFetch)).toEqual({ ok: false, reason: "network", route: "jobs" });
  });

  it("reports a body that is not JSON", async () => {
    const { doFetch } = fakeFetch({ events: () => new Response("<html>", { status: 200 }) });
    expect(await load(BASE, doFetch)).toEqual({ ok: false, reason: "shape", route: "events" });
  });

  it("reports a route that returns a private column", async () => {
    const { doFetch } = fakeFetch({ nodes: () => json(realRun.nodes.map((n) => ({ ...n, tenant_id: "x" }))) });
    expect(await load(BASE, doFetch)).toEqual({ ok: false, reason: "shape", route: "nodes" });
  });

  it("names the first failing route in route order", async () => {
    const { doFetch } = fakeFetch({
      events: () => json({}, 500),
      jobs: () => {
        throw new Error("offline");
      },
    });
    expect(await load(BASE, doFetch)).toEqual({ ok: false, reason: "network", route: "jobs" });
  });

  it("never carries response text or an error message", async () => {
    const { doFetch } = fakeFetch({
      workers: () => {
        throw new Error(MARKER);
      },
    });
    const result = await load(BASE, doFetch);
    expect(result).toEqual({ ok: false, reason: "network", route: "workers" });
    expect(JSON.stringify(result)).not.toContain(MARKER);
  });
});

describe("the size of a body", () => {
  const padded = (rows: unknown, bytes: number): string => {
    const text = JSON.stringify(rows);
    return text + " ".repeat(bytes - text.length);
  };

  it("accepts a body of exactly the cap", async () => {
    const { doFetch } = fakeFetch({
      events: () => new Response(padded(realRun.events, MAX_BODY_BYTES), { status: 200 }),
    });
    expect((await load(BASE, doFetch)).ok).toBe(true);
  });

  it("refuses a body one byte over the cap", async () => {
    const { doFetch } = fakeFetch({
      events: () => new Response(padded(realRun.events, MAX_BODY_BYTES + 1), { status: 200 }),
    });
    expect(await load(BASE, doFetch)).toEqual({ ok: false, reason: "shape", route: "events" });
  });

  it("stops reading a long body soon after the cap", async () => {
    const chunk = new TextEncoder().encode(" ".repeat(65_536));
    const total = 64;
    let pulled = 0;
    const stream = new ReadableStream<Uint8Array>({
      pull(controller) {
        pulled += 1;
        if (pulled > total) {
          controller.enqueue(new TextEncoder().encode("[]"));
          controller.close();
          return;
        }
        controller.enqueue(chunk);
      },
    });
    const { doFetch } = fakeFetch({ events: () => new Response(stream, { status: 200 }) });
    expect(await load(BASE, doFetch)).toEqual({ ok: false, reason: "shape", route: "events" });
    expect(pulled).toBeLessThan(total / 2);
  });
});
