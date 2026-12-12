import { useEffect, useState } from "react";

import type { LoadResult } from "./client";
import { COPY } from "./copy";
import { Dashboard } from "./Dashboard";
import { isValidMoment } from "./format";
import { Header } from "./Header";
import { Hero } from "./Hero";

// The load is started by the caller, so one view of the page is one request
// even when React runs an effect twice.
export function App({ result }: { result: Promise<LoadResult> }) {
  const [loaded, setLoaded] = useState<LoadResult | null>(null);

  useEffect(() => {
    let live = true;
    const settle = (value: LoadResult) => {
      if (live) setLoaded(value);
    };
    void result.then(settle, () => settle({ ok: false, reason: "network" }));
    return () => {
      live = false;
    };
  }, [result]);

  if (loaded === null) return <p role="status">{COPY.reading}</p>;
  if (!loaded.ok) {
    const noRun = loaded.reason === "status" && loaded.status === 404;
    return <p role="status">{noRun ? COPY.noRun : COPY.unreadable}</p>;
  }
  if (!isValidMoment(loaded.snapshot.run.recorded_at)) return <p role="status">{COPY.unreadable}</p>;
  return (
    <main className="flex min-h-screen w-full flex-col gap-3 px-6 py-3">
      <Header recordedAt={loaded.snapshot.run.recorded_at} />
      <Hero />
      <Dashboard snapshot={loaded.snapshot} />
    </main>
  );
}
