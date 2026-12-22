"use client";

import Link from "next/link";
import { useState } from "react";
import { formatWhen } from "@/lib/format";
import { stockPath } from "@/lib/news";
import type { Mention, Rumour } from "@/lib/types";
import { useMarket } from "./MarketProvider";
import { useAnswer } from "./useAnswer";

const STATUS: Record<Rumour["status"], { name: string; colour: string; says: string }> = {
  UNCONFIRMED: { name: "Unconfirmed", colour: "text-straw", says: "The company has not answered yet." },
  CONFIRMED: { name: "Confirmed", colour: "text-ink", says: "The company confirms it in a filing." },
  DENIED: { name: "Denied", colour: "text-ink", says: "The company denies it in a filing." },
  CLARIFIED: { name: "Answered", colour: "text-ink", says: "The company has filed something on this. Read it to see what it says." },
  NO_ANSWER: { name: "No answer", colour: "text-soft", says: "No answer from the company in 30 days." },
};

export function RumoursDesk() {
  const { instruments } = useMarket();
  const rumours = useAnswer<Rumour[]>("/api/rumours");
  const [open, setOpen] = useState(false);
  const names = Object.fromEntries(instruments.map((i) => [i.symbol, i.name]));
  const shown = rumours?.filter((r) => !open || r.status === "UNCONFIRMED") ?? [];
  return (
    <div className="wrap mt-4">
      <h1 className="text-3xl font-semibold">Rumours</h1>
      <p className="mt-2 max-w-[68ch] text-soft">What newspapers report from unnamed sources stays unconfirmed here until the company answers at the exchange. Fixed rules match the two, and they can be wrong, so read the filing.</p>
      <label className="mt-5 flex items-center gap-2 text-soft"><input type="checkbox" checked={open} onChange={(e) => setOpen(e.target.checked)} className="size-4 accent-straw" />Only unconfirmed ones</label>
      <div className="mt-3">
        {rumours === undefined ? <p className="py-6 text-soft">Getting rumours.</p>
          : rumours === null ? <p className="panel px-4 py-6">Data unavailable.</p>
          : shown.length === 0 ? <p className="panel px-4 py-6">None in the last 60 days. New ones appear here by themselves.</p>
          : <Rumours rumours={shown} names={names} />}
      </div>
    </div>
  );
}

function Rumours({ rumours, names }: { rumours: Rumour[]; names: Record<string, string> }) {
  return (
    <ul className="@container divide-y divide-line">
      {rumours.map((r) => {
        const { name, colour, says } = STATUS[r.status];
        return (
          <li key={r.id} className="grid gap-x-6 gap-y-1 py-4 @xl:grid-cols-[7rem_minmax(0,1fr)_9.5rem]">
            <time dateTime={r.started_at} className="text-soft">{formatWhen(r.started_at)}</time>
            <div className="min-w-0">
              {names[r.symbol] && <h2 className="font-semibold"><Link href={stockPath(r.symbol)} className="hover:underline">{names[r.symbol]}</Link></h2>}
              <p className="max-w-[62ch] text-lg leading-snug [overflow-wrap:anywhere]"><Source m={r.reports[0]!} /></p>
              <p className="mt-1 text-soft">{r.reports[0]!.label}{r.reports.length > 1 && ` and ${r.reports.length - 1} more ${r.reports.length === 2 ? "report" : "reports"}`}. {r.topic}.</p>
              <p className="mt-1.5 max-w-[62ch] text-soft">{says}{r.asked && !r.answer && " The exchange has asked the company about it."}</p>
              {r.answer && <p className="mt-1 max-w-[62ch] [overflow-wrap:anywhere]"><Source m={r.answer} /> <span className="text-soft">{formatWhen(r.answer.published_at)}</span></p>}
            </div>
            <p className={`font-semibold ${colour}`}>{name}</p>
          </li>
        );
      })}
    </ul>
  );
}

const Source = ({ m }: { m: Mention }) => m.url
  ? <a href={m.url} target="_blank" rel="noopener noreferrer nofollow" className="underline-offset-4 hover:underline">{m.title}</a>
  : <>{m.title}</>;

/** On a share's page: what is still open, and what was answered lately. */
export function OpenRumours({ symbol }: { symbol: string }) {
  const rumours = useAnswer<Rumour[]>(`/api/rumours?symbol=${encodeURIComponent(symbol)}`);
  const recent = rumours?.filter((r) => r.status === "UNCONFIRMED" || Date.now() - Date.parse(r.changed_at) < 7 * 86_400_000) ?? [];
  if (recent.length === 0) return null;
  return (
    <section aria-labelledby="rumours" className="mb-10">
      <h2 id="rumours" className="text-2xl font-semibold">Rumours</h2>
      <Rumours rumours={recent.slice(0, 3)} names={{}} />
    </section>
  );
}
