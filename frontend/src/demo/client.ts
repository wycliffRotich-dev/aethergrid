// The demo's only door to the network (ADR 0115, ADR 0116). It reads GET
// /public/run from one origin, once, with no headers, no credentials and no
// retry, and returns the snapshot only when it passes its strict schema. A
// failure carries a reason and, for a refused status, the status. It never
// carries response text or an error message. The body is read up to
// MAX_BODY_BYTES and no further.

import { runSnapshotSchema, type RunSnapshot } from "./schemas";

export type FetchLike = (url: string, init: RequestInit) => Promise<Response>;

export interface LoadOptions {
  fetch?: FetchLike;
  now?: () => Date;
}

export type LoadFailure =
  | { ok: false; reason: "base-url" }
  | { ok: false; reason: "network" }
  | { ok: false; reason: "status"; status: number }
  | { ok: false; reason: "shape" };

export type LoadResult = { ok: true; snapshot: RunSnapshot; fetchedAt: string } | LoadFailure;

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

export async function loadRun(baseUrl: string, options: LoadOptions = {}): Promise<LoadResult> {
  const origin = originOf(baseUrl);
  if (origin === null) return { ok: false, reason: "base-url" };
  const doFetch: FetchLike = options.fetch ?? ((url, init) => fetch(url, init));
  const now = options.now ?? (() => new Date());

  let response: Response;
  try {
    response = await doFetch(`${origin}/public/run`, {
      method: "GET",
      credentials: "omit",
      redirect: "error",
      cache: "no-store",
      referrerPolicy: "no-referrer",
      signal: AbortSignal.timeout(TIME_LIMIT_MS),
    });
  } catch {
    return { ok: false, reason: "network" };
  }
  if (!response.ok) return { ok: false, reason: "status", status: response.status };

  const read = await readBody(response);
  if (!read.ok) return { ok: false, reason: read.reason };
  let body: unknown;
  try {
    body = JSON.parse(read.text);
  } catch {
    return { ok: false, reason: "shape" };
  }
  const parsed = runSnapshotSchema.safeParse(body);
  if (!parsed.success) return { ok: false, reason: "shape" };
  return { ok: true, snapshot: parsed.data, fetchedAt: now().toISOString() };
}
