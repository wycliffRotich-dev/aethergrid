// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";

import { loadRun, MAX_BODY_BYTES, type FetchLike } from "./client";
import { realRunSnapshot } from "./fixtures/realRunSnapshot";

const BASE = "https://demo.example";
const NOW = new Date("2026-12-12T10:00:00.000Z");
const MARKER = "SECRET-BODY-TEXT";

interface Call {
  url: string;
  init: RequestInit;
}

const json = (body: unknown, status = 200): Response => new Response(JSON.stringify(body), { status });
const ok = (body: BodyInit | null): Response => new Response(body, { status: 200 });

function fakeFetch(respond: () => Response | Promise<Response> = () => json(realRunSnapshot)) {
  const calls: Call[] = [];
  const doFetch: FetchLike = async (url, init) => {
    calls.push({ url, init });
    return respond();
  };
  return { calls, doFetch };
}

const load = (base: string, doFetch: FetchLike) => loadRun(base, { fetch: doFetch, now: () => NOW });
const loadWith = (respond: () => Response | Promise<Response>) => load(BASE, fakeFetch(respond).doFetch);

afterEach(() => {
  vi.restoreAllMocks();
});

describe("the request", () => {
  it("asks for the run once", async () => {
    const { calls, doFetch } = fakeFetch();
    await load(BASE, doFetch);
    expect(calls.map((c) => c.url)).toEqual([`${BASE}/public/run`]);
  });

  it("sends a plain GET with no credentials, no headers and no body", async () => {
    const { calls, doFetch } = fakeFetch();
    await load(BASE, doFetch);
    expect(calls).toHaveLength(1);
    const { init } = calls[0];
    expect(init.method).toBe("GET");
    expect(init.credentials).toBe("omit");
    expect(init.redirect).toBe("error");
    expect(init.cache).toBe("no-store");
    expect(init.referrerPolicy).toBe("no-referrer");
    expect(init.headers).toBeUndefined();
    expect(init.body).toBeUndefined();
  });

  it("gives the request a time limit of ten seconds", async () => {
    const timeout = vi.spyOn(AbortSignal, "timeout");
    const { calls, doFetch } = fakeFetch();
    await load(BASE, doFetch);
    expect(timeout).toHaveBeenCalledTimes(1);
    expect(timeout).toHaveBeenCalledWith(10_000);
    expect(calls[0].init.signal).toBe(timeout.mock.results[0].value);
  });

  it("does not double the slash when the base ends with one", async () => {
    const { calls, doFetch } = fakeFetch();
    await load(`${BASE}/`, doFetch);
    expect(calls.map((c) => c.url)).toEqual([`${BASE}/public/run`]);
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
  it("returns the parsed snapshot and the time it was fetched", async () => {
    const { doFetch } = fakeFetch();
    expect(await load(BASE, doFetch)).toEqual({ ok: true, snapshot: realRunSnapshot, fetchedAt: NOW.toISOString() });
  });

  it.each([404, 429, 503])("reports the refused status %i and does not retry it", async (status) => {
    const { calls, doFetch } = fakeFetch(() => json({ error: MARKER }, status));
    expect(await load(BASE, doFetch)).toEqual({ ok: false, reason: "status", status });
    expect(calls).toHaveLength(1);
  });

  it("reports a failed request without the message of the error", async () => {
    const result = await loadWith(() => {
      throw new Error(MARKER);
    });
    expect(result).toEqual({ ok: false, reason: "network" });
    expect(JSON.stringify(result)).not.toContain(MARKER);
  });

  it("reports a body that is not JSON", async () => {
    expect(await loadWith(() => ok("<html>"))).toEqual({ ok: false, reason: "shape" });
  });

  it("reports a private column", async () => {
    const nodes = realRunSnapshot.nodes.map((node) => ({ ...node, tenant_id: "x" }));
    expect(await loadWith(() => json({ ...realRunSnapshot, nodes }))).toEqual({ ok: false, reason: "shape" });
  });

  it("reports an answer with no body", async () => {
    expect(await loadWith(() => ok(null))).toEqual({ ok: false, reason: "shape" });
  });

  it("refuses bytes that are not UTF-8", async () => {
    const text = JSON.stringify(realRunSnapshot);
    const at = text.indexOf("scenario-a");
    expect(at).toBeGreaterThan(0);
    const bytes = new TextEncoder().encode(text);
    bytes[at] = 0xff;
    expect(await loadWith(() => ok(bytes))).toEqual({ ok: false, reason: "shape" });
  });

  it("reports a stream that breaks mid-body as a network failure", async () => {
    const broken = () => {
      let sent = false;
      return new ReadableStream<Uint8Array>({
        pull(controller) {
          if (sent) {
            controller.error(new Error(MARKER));
            return;
          }
          sent = true;
          controller.enqueue(new TextEncoder().encode("{"));
        },
      });
    };
    const result = await loadWith(() => ok(broken()));
    expect(result).toEqual({ ok: false, reason: "network" });
    expect(JSON.stringify(result)).not.toContain(MARKER);
  });
});

describe("the size of a body", () => {
  const padded = (bytes: number): string => {
    const text = JSON.stringify(realRunSnapshot);
    return text + " ".repeat(bytes - text.length);
  };

  it("accepts a body of exactly the cap", async () => {
    expect((await loadWith(() => ok(padded(MAX_BODY_BYTES)))).ok).toBe(true);
  });

  it("refuses a body one byte over the cap", async () => {
    expect(await loadWith(() => ok(padded(MAX_BODY_BYTES + 1)))).toEqual({ ok: false, reason: "shape" });
  });

  it("stops reading a long body soon after the cap", async () => {
    const chunk = new TextEncoder().encode(" ".repeat(65_536));
    const total = 64;
    let pulled = 0;
    const long = () => new ReadableStream<Uint8Array>({
      pull(controller) {
        pulled += 1;
        if (pulled > total) {
          controller.enqueue(new TextEncoder().encode("{}"));
          controller.close();
          return;
        }
        controller.enqueue(chunk);
      },
    });
    expect(await loadWith(() => ok(long()))).toEqual({ ok: false, reason: "shape" });
    expect(pulled).toBeLessThan(total / 2);
  });
});
