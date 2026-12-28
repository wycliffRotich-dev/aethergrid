import type { ReactNode } from "react";

import { COPY } from "./copy";
import { formatUtc } from "./format";
import { SVG_WIDTH, ticksOf, xOf } from "./geometry";
import { parseRefusalBody, type RunSnapshot } from "./schemas";
import { viewOf } from "./view";

const clock = (iso: string) => formatUtc(iso).slice(11, 19);
const short = (id: string) => id.slice(0, 8);

function Panel({ title, wide, children }: { title: string; wide?: boolean; children: ReactNode }) {
  return (
    <section className={`rounded-2xl border border-blue-500/40 bg-blue-950/40 min-w-0 p-4 ${wide ? "lg:col-span-4" : "lg:col-span-1"}`}>
      <h2 className="mb-3 border-l-4 border-sky-400 pl-3 text-base font-bold uppercase text-sky-300">{title}</h2>
      {children}
    </section>
  );
}

function Rows({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-sm">
      {rows.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-slate-400">{label}</dt>
          <dd className="break-all">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Dashboard({ snapshot }: { snapshot: RunSnapshot }) {
  const view = viewOf(snapshot);
  if (view === null) return <p role="status">{COPY.unreadable}</p>;
  const { run, job, read_at } = snapshot;
  const { a, b, at, refusal, axisEnd } = view;
  const x = (seconds: number) => xOf(seconds, axisEnd);
  const body = parseRefusalBody(run.stale_renew_body);
  return (
    <>
      {view.refusedAfterDone && <p className="mx-auto max-w-4xl text-center text-lg text-slate-300">{COPY.summary}</p>}
      <div className="grid gap-3 lg:grid-cols-4">
        <Panel title={COPY.timeline} wide>
          <div className="overflow-x-auto">
            <svg viewBox={`0 0 ${SVG_WIDTH} 210`} role="img" aria-label={COPY.timeline} className="h-auto w-full min-w-[1000px] fill-slate-200 text-[13px]">
              <text x="0" y="60">{COPY.workerA}</text>
              <text x="0" y="78" className="fill-slate-400">{short(a.id)}</text>
              <text x="0" y="132">{COPY.workerB}</text>
              <text x="0" y="150" className="fill-slate-400">{short(b.id)}</text>
              <rect x={x(at.acquired)} y="48" width={x(at.reclaimed) - x(at.acquired)} height="32" rx="8" className="fill-blue-700" />
              <text x={x(at.acquired) + 12} y="69">{`${COPY.lease.toLowerCase()} ${short(run.lease_id)} \u2022 ${run.lease_length_seconds} s \u2022 ${COPY.renewedAt} ${clock(run.last_renewed_at)}`}</text>
              <line x1={x(at.expires)} x2={x(at.expires)} y1="30" y2="175" strokeDasharray="6 4" className="stroke-amber-400" strokeWidth="2" />
              <text x={x(at.expires)} y="20" textAnchor="middle" className="fill-amber-400">{`${clock(run.lease_expires_at)} ${COPY.leaseExpires}, ${clock(run.reclaimed_at)} ${COPY.jobReclaimed}`}</text>
              <rect x={x(at.second)} y="120" width={x(at.completed) - x(at.second)} height="32" rx="8" className="fill-emerald-700" />
              <text x={x(at.second) + 10} y="141">{COPY.secondLease}</text>
              <text x={x(at.completed)} y="170" textAnchor="end" className="fill-emerald-400">{`${clock(run.completed_at)} ${COPY.jobCompletedOnB}`}</text>
              <circle cx={x(at.refused)} cy="64" r="8" className="fill-red-500" />
              <text x={SVG_WIDTH} y="44" textAnchor="end" className="fill-red-400">{`${clock(run.refused_at)} ${COPY.workerALetter} ${refusal.operation} ${COPY.refusedWord}, ${run.stale_renew_status}`}</text>
              <line x1={x(0)} x2={x(axisEnd)} y1="182" y2="182" className="stroke-blue-500" />
              {ticksOf(axisEnd).map((t) => (
                <text key={t} x={x(t)} y="202" textAnchor="middle" className="fill-slate-400">{t === 0 ? clock(run.job_created_at) : `+${t} s`}</text>
              ))}
            </svg>
          </div>
        </Panel>
        <Panel title={COPY.refusal}>
          <Rows rows={[
            [COPY.status, <span className="rounded-full bg-red-900/70 px-3 py-0.5 text-red-200">{run.stale_renew_status}</span>],
            [COPY.operation, refusal.operation],
            [COPY.reason, refusal.reason],
            [COPY.lease, refusal.lease_id],
            [COPY.refusedAt, formatUtc(refusal.refused_at)],
          ]} />
          {body && <pre className="mt-3 whitespace-pre-wrap break-all rounded-lg bg-black/40 p-3 text-xs">{JSON.stringify(body)}</pre>}
          <div className="mt-3 space-y-1 text-sm text-slate-300">
            {view.refusedAfterReclaim && <p>{`${COPY.wasRefused} ${run.stale_renew_status}.`}</p>}
            {view.refusedAfterDone && <p>{`${COPY.wasComplete} ${refusal.reason}.`}</p>}
          </div>
        </Panel>
        <Panel title={COPY.cluster}>
          <Rows rows={view.cluster.map(({ node, worker }) => [
            `${COPY.node} ${node.name}`,
            `${node.capacity_cpu_cores} cores, ${node.capacity_memory_mib} MiB, worker ${worker?.status ?? "none"}${worker && view.readAfterRun ? ` ${COPY.afterRun}` : ""}`,
          ])} />
          <p className="my-2 border-b border-blue-500/30 pb-2 text-xs text-slate-400">{`${COPY.readAt} ${formatUtc(read_at)}`}</p>
          <Rows rows={[
            [COPY.job, short(job.id)],
            [COPY.status, <span className="rounded-full bg-emerald-900/70 px-3 py-0.5 text-emerald-200">{job.status}</span>],
            [COPY.resources, `${job.cpu_cores} CPU, ${job.memory_mib} MiB, ${job.vram_mib} MiB VRAM`],
            [COPY.retries, `${job.retry_count} of ${job.max_retries} used`],
            [COPY.ranOn, job.started_at && job.completed_at ? `${view.ranOn} \u2022 ${clock(job.started_at)} to ${clock(job.completed_at)}` : view.ranOn],
          ]} />
        </Panel>
        <Panel title={`${COPY.events} \u2022 ${view.eventCount} ${COPY.eventsWord}, ${view.refusalCount} ${view.refusalCount === 1 ? COPY.refusalWord : COPY.refusalsWord}`}>
          <ul aria-label="events" className="divide-y divide-blue-500/20 text-sm">
            {view.rows.map((row) => (
              <li key={row.id} data-kind={row.refusal ? "refusal" : "event"} className={`flex gap-6 py-0.5 ${row.refusal ? "text-red-300" : ""}`}>
                <span className="text-slate-400">{clock(row.at)}</span>
                <span>{row.refusal ? `${row.refusal.operation} ${COPY.refusedWord}, ${row.refusal.reason}` : row.event}</span>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title={COPY.checked}>
          <div className="space-y-2 text-sm text-slate-300">
            <p>{COPY.checkedNamed}</p>
            <p>{COPY.checkedNone}</p>
            <p>{COPY.checkedOther}</p>
            <p>{COPY.checkedOutcome}</p>
            <p className="text-slate-400">{COPY.checkedWhere}</p>
          </div>
        </Panel>
      </div>
    </>
  );
}
