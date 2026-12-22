"use client";

import Link from "next/link";
import { useState } from "react";
import { onDay, radarNotice, SEVERITIES } from "@/lib/alerts";
import { stockPath } from "@/lib/news";
import type { Severity } from "@/lib/types";
import { useMe } from "./Gate";
import { useMarket } from "./MarketProvider";
import { NotifySwitch } from "./NotifySwitch";
import { StoryList } from "./StoryList";
import { ShockList } from "./ShockList";

export function AlertsDesk() {
  const { owner } = useMe();
  return owner ? <OwnerAlerts /> : (
    <div className="wrap mt-4">
      <h1 className="text-3xl font-semibold">Alerts</h1>
      <p className="mt-2 max-w-[68ch] text-soft">A share appears here when an important headline comes out about it, or when far more is written about it than usual.</p>
      <NotifySwitch />
      <div className="mt-6"><StoryList /></div>
    </div>
  );
}

function OwnerAlerts() {
  const { shocks, status, instruments } = useMarket();
  const [least, setLeast] = useState<Severity>("LOW");
  const [sector, setSector] = useState("");
  const names = Object.fromEntries(instruments.map((i) => [i.symbol, i.name]));
  const sectorOf = Object.fromEntries(instruments.map((i) => [i.symbol, i.sector]));
  const sectors = [...new Set(instruments.filter((i) => i.kind === "equity").map((i) => i.sector))].sort();

  const wanted = Object.fromEntries(Object.entries(shocks).filter(([, s]) =>
    SEVERITIES[s.severity].level >= SEVERITIES[least].level && (!sector || sectorOf[s.symbol] === sector)));
  const today = onDay(wanted, status?.day.date);
  const earlier = Object.values(wanted).filter((s) => !today.includes(s)).sort((a, b) => Date.parse(b.started_at) - Date.parse(a.started_at));
  const radar = status?.radar ?? null;
  const problem = status ? radarNotice(radar) : null;
  const unusual = radar?.activity.filter((a) => a.score >= 15) ?? [];

  return (
    <div className="wrap mt-4">
      <h1 className="text-3xl font-semibold">Alerts</h1>
      <p className="mt-2 max-w-[68ch] text-soft">
        A share appears here when its price, trading or news is far from what is usual for it.
        {radar?.past_alerts_per_day != null && ` On the last ${radar.past_days} trading days, price and trading alone would have raised about ${radar.past_alerts_per_day} a day.`}
      </p>
      <NotifySwitch />
      {problem && <p className="panel mt-5 max-w-[72ch] px-4 py-2.5">{problem}</p>}

      <div className="mt-8 grid gap-x-16 gap-y-12 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <section aria-labelledby="today" className="min-w-0">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-3">
            <h2 id="today" className="text-2xl font-semibold">Sudden moves today</h2>
            <div className="flex flex-wrap gap-2">
              <select aria-label="Severity" value={least} onChange={(e) => setLeast(e.target.value as Severity)} className="control">
                <option value="LOW">Any severity</option><option value="MEDIUM">Medium or more</option><option value="HIGH">High or more</option><option value="CRITICAL">Critical only</option>
              </select>
              <select aria-label="Sector" value={sector} onChange={(e) => setSector(e.target.value)} className="control max-w-52">
                <option value="">All sectors</option>{sectors.map((s) => <option key={s}>{s}</option>)}
              </select>
            </div>
          </div>
          <ShockList shocks={today} names={names} empty={problem ? "Nothing to show yet." : "No sudden moves. New ones appear here and as a pop-up on every page."} />
          {earlier.length > 0 && (
            <>
              <h2 className="mt-12 mb-2 text-2xl font-semibold">Earlier this week</h2>
              <ShockList shocks={earlier} names={names} empty="" />
            </>
          )}
          <h2 className="mt-12 mb-2 text-2xl font-semibold">News alerts</h2>
          <StoryList />
        </section>

        <section aria-labelledby="unusual">
          <h2 id="unusual" className="text-2xl font-semibold">Unusual activity</h2>
          <p className="mt-2 text-sm text-soft">Odd posting or trading patterns in the last day, from 0 to 100. It is not a claim about anyone.</p>
          {unusual.length > 0 ? (
            <ul className="mt-3 divide-y divide-line">
              {unusual.map((a) => (
                <li key={a.symbol} className="py-3">
                  <p className="flex justify-between gap-4"><Link href={stockPath(a.symbol)} className="hover:underline">{names[a.symbol] ?? a.symbol}</Link><strong className="font-semibold">{a.score}</strong></p>
                  <ul className="mt-1 text-sm text-soft">{a.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                </li>
              ))}
            </ul>
          ) : <p className="mt-4">{radar ? "Nothing unusual right now." : "Not known yet."}</p>}
        </section>
      </div>
    </div>
  );
}
