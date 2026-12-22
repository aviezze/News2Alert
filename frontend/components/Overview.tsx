"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { stockPath } from "@/lib/news";
import { type Mover, overview } from "@/lib/overview";
import { getJson, useMarket } from "./MarketProvider";
import { Move } from "./Move";

interface Flow { day: string; net: number }

function useFlow(): Flow | null {
  const { epoch } = useMarket();
  const [flow, setFlow] = useState<Flow | null>(null);
  useEffect(() => { if (epoch > 0) void getJson<Flow | null>("/api/flows").then(setFlow); }, [epoch]);
  return flow;
}

export function Overview() {
  const flow = useFlow();
  const { instruments, quotes } = useMarket();
  const o = overview(instruments, quotes);
  if (!o) return null;
  const strongest = Math.max(1, ...o.sectors.map((s) => Math.abs(s.pct)));
  return (
    <section aria-label="The day at a glance" className="mt-12 grid gap-x-12 gap-y-10 md:grid-cols-2 lg:grid-cols-[minmax(0,5fr)_minmax(0,3fr)_minmax(0,3fr)]">
      <div className="md:col-span-2 lg:col-span-1">
        <h2 className="text-2xl font-semibold">{o.mood}</h2>
        <p className="mt-1 text-soft">{o.rising} of {o.counted} shares are up today.</p>
        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-down/60" role="img" aria-label={`${o.rising} of ${o.counted} rising`}>
          <div className="h-full origin-left bg-up" style={{ transform: `scaleX(${o.rising / o.counted})` }} />
        </div>
        {flow && <p className="mt-4">Foreign investors {flow.net >= 0 ? "bought" : "sold"} ₹{Math.abs(Math.round(flow.net)).toLocaleString("en-IN")} crore more of Indian shares than they {flow.net >= 0 ? "sold" : "bought"}. <span className="text-soft">NSDL report of {new Date(`${flow.day}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}, for trades up to the day before.</span></p>}
        <h3 className="mt-6 font-semibold">Sectors</h3>
        <ul className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3">
          {o.sectors.map((s) => (
            <li key={s.name} className="rounded-lg px-3 py-2" title={`${s.count} ${s.count === 1 ? "share" : "shares"}`}
              style={{ background: `color-mix(in oklab, var(${s.pct >= 0 ? "--color-up" : "--color-down"}) ${Math.round(8 + 30 * (Math.abs(s.pct) / strongest))}%, var(--color-panel))` }}>
              <span className="block text-sm leading-snug">{s.name}</span>
              <span className="font-semibold">{s.pct > 0 ? "+" : s.pct < 0 ? "−" : ""}{Math.abs(s.pct).toFixed(2)}%</span>
            </li>
          ))}
        </ul>
      </div>
      <Movers title="Top gainers" rows={o.gainers} empty="No share is up." />
      <Movers title="Top losers" rows={o.losers} empty="No share is down." />
    </section>
  );
}

function Movers({ title, rows, empty }: { title: string; rows: Mover[]; empty: string }) {
  return (
    <div>
      <h2 className="text-2xl font-semibold">{title}</h2>
      {rows.length === 0 && <p className="mt-2 text-soft">{empty}</p>}
      <ul className="mt-1 divide-y divide-line">
        {rows.map((m) => <li key={m.symbol} className="flex justify-between gap-4 py-2.5"><Link href={stockPath(m.symbol)} className="hover:underline">{m.name}</Link><Move pct={m.pct} /></li>)}
      </ul>
    </div>
  );
}
