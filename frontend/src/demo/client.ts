// The demo's only door to the network (ADR 0115). It reads the eight public
// routes of one origin, once each, with no headers, no credentials and no
// retry, and returns the run only when every route passes its schema. A
// failure names the route and, for a refused status, the status. It never
// carries response text or an error message. Each body is read up to
// MAX_BODY_BYTES and no further.

import type { z } from "zod";

import { runSchema, type Run } from "./schemas";

export const ROUTES = [
  "nodes",
  "jobs",
  "workers",
  "leases",
  "events",
  "lease-reclaims",
  "lease-refusals",
  "scenario-runs",
] as const;

export type Route = (typeof ROUTES)[number];

export type FetchLike = (url: string, init: RequestInit) => Promise<Response>;

export interface LoadOptions {
  fetch?: FetchLike;
  now?: () => Date;
}

export type LoadFailure =
  | { ok: false; reason: "base-url" }
  | { ok: false; reason: "network"; route: Route }
  | { ok: false; reason: "status"; route: Route; status: number }
  | { ok: false; reason: "shape"; route: Route };

export type LoadResult = { ok: true; run: Run; fetchedAt: string } | LoadFailure;

type RouteOutcome = { ok: true; rows: unknown } | LoadFailure;

const TIME_LIMIT_MS = 10_000;
export const MAX_BODY_BYTES = 1_048_576;
const LOCAL_HOSTS = new Set(["127.0.0.1", "localhost"]);

// The base must be an origin and nothing more: https, or http only on this
// machine, with no credentials, path, query or fragment.
function originOf(baseUrl: string): string | null {
  if (baseUrl.includes("?") || baseUrl.includes("#")) return null;
  let url: URL;
  try {
    url = new URL(baseUrl);
  } catch {
    return null;
  }
  const secure = url.protocol === "https:";
  const local = url.protocol === "http:" && LOCAL_HOSTS.has(url.hostname);
  if (!secure && !local) return null;
  if (url.username !== "" || url.password !== "") return null;
  if (url.pathname !== "/") return null;
  return url.origin;
}

type BodyRead = { ok: true; text: string } | { ok: false; reason: "network" | "shape" };

// Reads the body chunk by chunk and stops past MAX_BODY_BYTES, so an
// oversized body is cancelled before it is kept. Bytes that are not UTF-8 are
// a shape failure; a broken stream, including the time limit firing, is a
// network failure.
async function readBody(response: Response): Promise<BodyRead> {
  if (response.body === null) return { ok: true, text: "" };
  const reader = response.body.getReader();
  const stop = (reason: "network" | "shape"): BodyRead => {
    reader.cancel().catch(() => undefined);
    return { ok: false, reason };
  };
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let size = 0;
  let text = "";
  for (;;) {
    let chunk: Awaited<ReturnType<typeof reader.read>>;
    try {
      chunk = await reader.read();
    } catch {
      return stop("network");
    }
    if (chunk.done) break;
    size += chunk.value.byteLength;
    if (size > MAX_BODY_BYTES) return stop("shape");
    try {
      text += decoder.decode(chunk.value, { stream: true });
    } catch {
      return stop("shape");
    }
  }
  try {
    text += decoder.decode();
  } catch {
    return { ok: false, reason: "shape" };
  }
  return { ok: true, text };
}

async function readRoute(origin: string, route: Route, doFetch: FetchLike): Promise<RouteOutcome> {
  let response: Response;
  try {
    response = await doFetch(`${origin}/public/${route}`, {
      method: "GET",
      credentials: "omit",
      redirect: "error",
      cache: "no-store",
      referrerPolicy: "no-referrer",
      signal: AbortSignal.timeout(TIME_LIMIT_MS),
    });
  } catch {
    return { ok: false, reason: "network", route };
  }
  if (!response.ok) return { ok: false, reason: "status", route, status: response.status };

  const read = await readBody(response);
  if (!read.ok) {
    return read.reason === "network"
      ? { ok: false, reason: "network", route }
      : { ok: false, reason: "shape", route };
  }
  const text = read.text;
  let body: unknown;
  try {
    body = JSON.parse(text);
  } catch {
    return { ok: false, reason: "shape", route };
  }
  const schema: z.ZodType = runSchema.shape[route];
  const parsed = schema.safeParse(body);
  return parsed.success ? { ok: true, rows: parsed.data } : { ok: false, reason: "shape", route };
}

export async function loadRun(baseUrl: string, options: LoadOptions = {}): Promise<LoadResult> {
  const origin = originOf(baseUrl);
  if (origin === null) return { ok: false, reason: "base-url" };
  const doFetch: FetchLike = options.fetch ?? ((url, init) => fetch(url, init));
  const now = options.now ?? (() => new Date());

  // All eight are sent together and each settles to an outcome, so one
  // failure never stops the others from being sent. The first failure in
  // route order is the one reported.
  const outcomes = await Promise.all(
    ROUTES.map(async (route) => [route, await readRoute(origin, route, doFetch)] as const),
  );
  const rows: Record<string, unknown> = {};
  for (const [route, outcome] of outcomes) {
    if (!outcome.ok) return outcome;
    rows[route] = outcome.rows;
  }

  // Every key passed its own schema above, so this parse only types the
  // run. It cannot fail while runSchema holds no rule across routes.
  const run = runSchema.safeParse(rows);
  if (!run.success) {
    const failing = new Set(run.error.issues.map((issue) => issue.path[0]));
    return { ok: false, reason: "shape", route: ROUTES.find((r) => failing.has(r)) ?? "scenario-runs" };
  }
  return { ok: true, run: run.data, fetchedAt: now().toISOString() };
}
