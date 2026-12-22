"use client";

import { useEffect, useState } from "react";
import { formatWhen } from "@/lib/format";
import { getJson, useMarket } from "./MarketProvider";
import { useAnswer } from "./useAnswer";

interface Row { lag: string; cases: number; tone: number | null; tone_chance: number | null; count: number | null; count_chance: number | null }

function link(r: number | null, p: number | null): string {
  if (r === null || p === null) return "Not enough stories yet";
  const size = Math.abs(r);
  const words = p > 0.05 ? "no clear link" : size < 0.1 ? "a very weak link" : size < 0.3 ? "a weak link" : size < 0.5 ? "a clear link" : "a strong link";
  return `${r > 0 ? "+" : r < 0 ? "−" : ""}${size.toFixed(2)}, ${words} (p ${p < 0.001 ? "below 0.001" : p.toFixed(3)})`;
}

export function LabDesk() {
  const { instruments, epoch } = useMarket();
  const [symbol, setSymbol] = useState("");
  const [rows, setRows] = useState<Row[] | null>(null);
  useEffect(() => {
    if (epoch === 0) return;
    let current = true;
    setRows(null);
    void getJson<Row[]>(`/api/lab${symbol ? `?symbol=${encodeURIComponent(symbol)}` : ""}`).then((r) => { if (current) setRows(r ?? []); });
    return () => { current = false; };
  }, [symbol, epoch]);
  const shares = instruments.filter((i) => i.kind === "equity" && i.priced).sort((a, b) => a.name.localeCompare(b.name));
  return (
    <div className="wrap mt-4">
      <h1 className="text-3xl font-semibold">Lag Lab</h1>
      <p className="mt-2 max-w-[70ch] text-soft">Do prices move after news and posts? Each quarter-hour with stories is compared with what the share did next, over the last 60 days. A link runs from −1 to +1, and 0 means none.</p>
      <select aria-label="Share" value={symbol} onChange={(e) => setSymbol(e.target.value)} className="control mt-6"><option value="">All shares together</option>{shares.map((i) => <option key={i.symbol} value={i.symbol}>{i.name}</option>)}</select>
      {rows?.length === 0 && <p className="panel mt-5 max-w-[72ch] px-4 py-2.5">Data unavailable.</p>}
      {rows && rows.length > 0 && (
        <ul className="mt-5 divide-y divide-line">
          {rows.map((r) => (
            <li key={r.lag} className="grid gap-x-8 gap-y-1 py-3 md:grid-cols-[10rem_minmax(0,1fr)_minmax(0,1fr)]">
              <p><span className="font-semibold">{r.lag} later</span><br /><span className="text-sm text-soft">{r.cases} cases</span></p>
              <p><span className="text-sm text-soft">Tone against the move</span><br />{link(r.tone, r.tone_chance)}</p>
              <p><span className="text-sm text-soft">Number of stories against the size of the move</span><br />{link(r.count, r.count_chance)}</p>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-4 max-w-[70ch] text-sm text-soft">It needs 20 cases, and news is only collected while News2Alert runs. Stories on the same day overlap, so the p-values look surer than they are. A link does not show that news caused the move.</p>
      <FirstReports names={Object.fromEntries(instruments.map((i) => [i.symbol, i.name]))} />
    </div>
  );
}

interface First {
  stories: { symbol: string; topic: string; sources: { label: string; title: string; url: string | null; at: string; minutes: number }[]; moves: { before: number | null; quarter: number | null; hour: number | null } | null }[];
  sources: { label: string; stories: number; first: number; behind: number }[];
}
const later = (minutes: number) => minutes < 1 ? "first" : minutes < 90 ? `${Math.round(minutes)} min later` : `${(minutes / 60).toFixed(1)} hours later`;
const percent = (n: number | null) => n === null ? "not known" : `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n).toFixed(2)}%`;

/** Which source had a story first, and what the price did around it. */
function FirstReports({ names }: { names: Record<string, string> }) {
  const found = useAnswer<First>("/api/lab/first");
  return (
    <section aria-labelledby="first" className="mt-16">
      <h2 id="first" className="text-2xl font-semibold">Who was first?</h2>
      <p className="mt-2 max-w-[70ch] text-soft">Stories that at least two sources carried within twelve hours, by the times the sources give. Rules match them by share and subject, so a match can be wrong.</p>
      {found === undefined ? <p className="py-6 text-soft">Comparing sources.</p> : found === null ? <p className="panel mt-5 max-w-[72ch] px-4 py-2.5">Data unavailable.</p> : found.stories.length === 0 ? <p className="panel mt-5 max-w-[72ch] px-4 py-2.5">No story from two sources yet. It takes some trading days to fill.</p> : (
        <div className="mt-6 grid gap-x-16 gap-y-10 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <ul className="min-w-0 divide-y divide-line">
            {found.stories.map((s) => (
              <li key={s.symbol + s.sources[0]!.at + s.topic} className="py-4">
                <h3 className="font-semibold">{names[s.symbol] ?? s.symbol} <span className="font-normal text-soft">{s.topic}, {formatWhen(s.sources[0]!.at)}</span></h3>
                <ol className="mt-1.5 space-y-1">{s.sources.map((x) => <li key={x.label} className="max-w-[72ch] [overflow-wrap:anywhere]"><span className="text-straw">{x.label}, {later(x.minutes)}.</span> {x.url ? <a href={x.url} target="_blank" rel="noopener noreferrer nofollow" className="underline-offset-4 hover:underline">{x.title}</a> : x.title}</li>)}</ol>
                <p className="mt-1.5 text-sm text-soft">{s.moves ? `Price: ${percent(s.moves.before)} in the half hour before, ${percent(s.moves.quarter)} fifteen minutes after, ${percent(s.moves.hour)} an hour after.` : "The market was closed, or its price at that time is not stored."}</p>
              </li>
            ))}
          </ul>
          <table className="h-fit w-full text-left [&_td]:py-1.5 [&_th]:py-1.5 [&_th]:font-normal">
            <thead className="border-b border-line text-soft"><tr><th>Source</th><th className="text-right">First</th><th className="text-right">Usual delay</th></tr></thead>
            <tbody>{found.sources.map((s) => <tr key={s.label} className="border-b border-line/60"><td>{s.label}</td><td className="text-right">{s.first} of {s.stories}</td><td className="text-right">{s.behind < 1 ? "none" : `${Math.round(s.behind)} min`}</td></tr>)}</tbody>
          </table>
        </div>
      )}
      <p className="mt-4 max-w-[70ch] text-sm text-soft">Fewer than 20 stories are only examples. NSE’s feed is read every five minutes, and prices are for each quarter-hour.</p>
    </section>
  );
}
