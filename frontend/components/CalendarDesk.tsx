"use client";

import Link from "next/link";
import { useState } from "react";
import { formatDay, formatLongDay, formatWhen } from "@/lib/format";
import { stockPath } from "@/lib/news";
import type { DateEvent } from "@/lib/types";
import { useDesk } from "./DeskProvider";
import { useMarket } from "./MarketProvider";
import { useAnswer } from "./useAnswer";

const noon = (day: string) => `${day}T12:00:00+05:30`;
const today = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());

export function CalendarDesk() {
  const { instruments } = useMarket();
  const { desk } = useDesk();
  const events = useAnswer<DateEvent[]>("/api/calendar");
  const [mine, setMine] = useState(false);
  const [results, setResults] = useState(false);
  const names = Object.fromEntries(instruments.map((i) => [i.symbol, i.name]));
  const wanted = events?.filter((e) => (!mine || desk?.watchlist.includes(e.symbol)) && (!results || e.kind === "results")) ?? [];
  const now = today();
  const ahead = wanted.filter((e) => e.day >= now), past = wanted.filter((e) => e.day < now).reverse();
  return (
    <div className="wrap mt-4">
      <h1 className="text-3xl font-semibold">Calendar</h1>
      <p className="mt-2 max-w-[68ch] text-soft">Results, board meetings, dividends, bonuses and splits, as companies filed them with the NSE. A day that nobody has announced yet is not here.</p>
      <div className="mt-5 flex flex-wrap gap-x-6 gap-y-2 text-soft">
        <label className="flex items-center gap-2"><input type="checkbox" checked={results} onChange={(e) => setResults(e.target.checked)} className="size-4 accent-straw" />Only results</label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} className="size-4 accent-straw" />Only my watchlist</label>
      </div>
      {events === undefined ? <p className="py-6 text-soft">Getting dates.</p> : events === null ? <p className="panel mt-4 px-4 py-6">Data unavailable.</p> : (
        <>
          {ahead.length > 0 ? <Days events={ahead} names={names} now={now} /> : <p className="panel mt-4 px-4 py-6">Nothing announced yet. New dates appear here by themselves.</p>}
          {past.length > 0 && <><h2 className="mt-14 text-2xl font-semibold">The last two weeks</h2><Days events={past} names={names} now={now} /></>}
        </>
      )}
    </div>
  );
}

function Days({ events, names, now }: { events: DateEvent[]; names: Record<string, string>; now: string }) {
  const days = [...new Set(events.map((e) => e.day))];
  return (
    <ul className="mt-2 divide-y divide-line">
      {days.map((day) => (
        <li key={day} className="grid gap-x-8 gap-y-2 py-4 sm:grid-cols-[13rem_minmax(0,1fr)]">
          <h3 className={day === now ? "text-straw" : ""}><time dateTime={day}>{day === now ? "Today" : formatLongDay(noon(day))}</time></h3>
          <ul className="space-y-1.5">
            {events.filter((e) => e.day === day).map((e) => (
              <li key={e.symbol + e.kind} className="[overflow-wrap:anywhere]"><Link href={stockPath(e.symbol)} className="font-semibold hover:underline">{names[e.symbol] ?? e.symbol}</Link> <What e={e} /></li>
            ))}
          </ul>
        </li>
      ))}
    </ul>
  );
}

function What({ e }: { e: DateEvent }) {
  return <span className="text-soft" title={`Filed ${formatWhen(e.filed_at)}`}>{e.url ? <a href={e.url} target="_blank" rel="noopener noreferrer nofollow" className="underline underline-offset-4 hover:text-ink">{e.title}</a> : e.title}</span>;
}

/** On a share's page: the next dates it has announced. */
export function Coming({ symbol }: { symbol: string }) {
  const events = useAnswer<DateEvent[]>(`/api/calendar?symbol=${encodeURIComponent(symbol)}`);
  const ahead = events?.filter((e) => e.day >= today()).slice(0, 4) ?? [];
  if (ahead.length === 0) return null;
  return (
    <section aria-labelledby="coming" className="mb-10">
      <h2 id="coming" className="text-2xl font-semibold">Coming up</h2>
      <ul className="mt-3 space-y-1.5">{ahead.map((e) => <li key={e.day + e.kind} className="flex gap-5"><time dateTime={e.day} className="w-28 shrink-0">{formatDay(noon(e.day))}</time><What e={e} /></li>)}</ul>
    </section>
  );
}
