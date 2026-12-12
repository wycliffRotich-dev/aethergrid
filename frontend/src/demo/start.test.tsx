import { act, waitFor } from "@testing-library/react";
import type { Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { FetchLike } from "./client";
import { realRunSnapshot } from "./fixtures/realRunSnapshot";
import { start } from "./start";

const ORIGIN = "http://127.0.0.1:8020";
const NOW = new Date("2027-01-02T03:04:05.000Z");

const okFetch = () =>
  vi.fn<FetchLike>(() => Promise.resolve(new Response(JSON.stringify(realRunSnapshot), { status: 200 })));

let mounted: Root | null = null;

const mount = async (origin: string | undefined, doFetch: FetchLike): Promise<HTMLElement> => {
  const host = document.createElement("div");
  await act(async () => {
    mounted = start(host, origin, { fetch: doFetch, now: () => NOW });
  });
  return host;
};

afterEach(async () => {
  const root = mounted;
  mounted = null;
  await act(async () => {
    root?.unmount();
  });
});

describe("start", () => {
  it("makes one request for one view, even under StrictMode", async () => {
    const doFetch = okFetch();
    const page = await mount(ORIGIN, doFetch);
    await waitFor(() => expect(page.textContent).toContain("Recorded run"));
    expect(doFetch).toHaveBeenCalledTimes(1);
  });

  it("asks for the one route at the origin it was given", async () => {
    const doFetch = okFetch();
    const page = await mount(ORIGIN, doFetch);
    await waitFor(() => expect(page.textContent).toContain("Recorded run"));
    expect(doFetch.mock.calls[0]?.[0]).toBe("http://127.0.0.1:8020/public/run");
  });

  it.each<[string, string | undefined]>([
    ["missing", undefined],
    ["empty", ""],
    ["http on a host that is not local", "http://example.com"],
    ["more than an origin", "https://example.com/path"],
  ])("says the record could not be read when the origin is %s", async (_name, origin) => {
    const doFetch = okFetch();
    const page = await mount(origin, doFetch);
    await waitFor(() => expect(page.textContent).toContain("The record could not be read."));
    expect(doFetch).not.toHaveBeenCalled();
  });
});
