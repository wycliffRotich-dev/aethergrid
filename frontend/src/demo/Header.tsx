import logo from "./assets/logo.png";
import { COPY } from "./copy";
import { formatUtc } from "./format";

const pill = "rounded-full border border-blue-500/40 bg-blue-950/60 px-5 py-2 text-sm uppercase text-slate-100";

export function Header({ recordedAt }: { recordedAt: string }) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-4">
      <a href={COPY.siteHome}>
        <img src={logo} alt={COPY.logoName} className="h-16 w-auto" />
      </a>
      <p className={pill}>{COPY.subject}</p>
      <p className={pill}>{`${COPY.recordedRun} \u2022 ${formatUtc(recordedAt)}`}</p>
    </header>
  );
}
