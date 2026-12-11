// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const STORAGE_KEY = "aethergrid_api_key";
const KEY = "test-key-not-a-real-credential";

async function load() {
  vi.resetModules();
  return import("./authKey");
}

describe("the API key store (ADR 0024)", () => {
  beforeEach(() => {
    sessionStorage.clear();
    localStorage.clear();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("holds a key it was given", async () => {
    const store = await load();
    store.setApiKey(KEY);
    expect(store.getApiKey()).toBe(KEY);
  });

  it("keeps the key for the tab only, never in localStorage", async () => {
    const store = await load();
    store.setApiKey(KEY);
    expect(sessionStorage.getItem(STORAGE_KEY)).toBe(KEY);
    expect(localStorage.length).toBe(0);
  });

  it("forgets the key when it is cleared", async () => {
    const store = await load();
    store.setApiKey(KEY);
    store.setApiKey(null);
    expect(store.getApiKey()).toBeNull();
    expect(sessionStorage.getItem(STORAGE_KEY)).toBeNull();
  });

  it("starts with no key when storage is empty", async () => {
    const store = await load();
    expect(store.getApiKey()).toBeNull();
  });

  it("tells a listener when the key changes, and stops after unsubscribe", async () => {
    const store = await load();
    const seen: Array<string | null> = [];
    const stop = store.subscribeApiKey((k) => seen.push(k));
    store.setApiKey(KEY);
    stop();
    store.setApiKey(null);
    expect(seen).toEqual([KEY]);
  });

  it("never logs the key", async () => {
    const spies = (["log", "info", "warn", "error", "debug"] as const).map((m) =>
      vi.spyOn(console, m).mockImplementation(() => {}),
    );
    const store = await load();
    store.setApiKey(KEY);
    store.setApiKey(null);
    spies.forEach((spy) => expect(spy).not.toHaveBeenCalled());
  });
});
