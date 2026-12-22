import Link from "next/link";
import { headline } from "@/lib/alerts";
import { formatTime, formatWhen } from "@/lib/format";
import { stockPath } from "@/lib/news";
import type { Shock } from "@/lib/types";
import { SeverityMark } from "./SeverityMark";

interface Props { shocks: Shock[]; names: Record<string, string>; empty: string }

export function ShockList({ shocks, names, empty }: Props) {
  if (shocks.length === 0) return <p className="panel px-4 py-6">{empty}</p>;
  return (
    <ul className="divide-y divide-line">
      {shocks.map((s) => (
        <li key={s.id} className="grid gap-x-6 gap-y-2 py-5 sm:grid-cols-[7rem_minmax(0,1fr)_6.5rem]">
          <p className="text-soft">
            <time dateTime={s.started_at}>{formatWhen(s.started_at)}</time>
            {s.ended_at && <span className="block text-sm">until {formatTime(s.ended_at)}</span>}
          </p>
          <div className="min-w-0">
            <h3 className="text-lg font-semibold"><Link href={stockPath(s.symbol)} className="hover:underline">{headline(s, names[s.symbol] ?? s.symbol)}</Link></h3>
            <ul className="mt-1 max-w-[68ch] space-y-0.5 text-soft">{s.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
            <Causes shock={s} />
          </div>
          <div><SeverityMark severity={s.severity} /></div>
        </li>
      ))}
    </ul>
  );
}

export function Causes({ shock }: { shock: Shock }) {
  if (shock.causes.length === 0) return <p className="mt-2 text-sm text-soft">No news about it was found.</p>;
  return (
    <div className="mt-3 text-sm">
      <p className="text-soft">In the news around that time, which may or may not be the reason:</p>
      <ul className="mt-1 space-y-1">
        {shock.causes.slice(0, 3).map((c) => (
          <li key={c.title} className="[overflow-wrap:anywhere]">
            {c.url ? <a href={c.url} target="_blank" rel="noopener noreferrer nofollow" className="underline decoration-line underline-offset-4 hover:decoration-ink">{c.title}</a> : c.title}
            <span className="text-soft"> {c.label}, {formatWhen(c.published_at)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
