"use client";

import Link from "next/link";
import { useState } from "react";
import { GROUPS, type Group } from "@/lib/groups";
import { priceTable, sensexChart, tableHeight } from "@/lib/outside";
import { onlyOnNse } from "@/lib/people";
import { useMarket } from "./MarketProvider";
import { OutsideFrame, TradingView } from "./OutsideChart";
import { StoryList } from "./StoryList";
import { ToneBoard } from "./ToneBoard";

/** The Market page for everyone but the owner: prices from TradingView, news from here. */
export function OutsideMarket() {
  const { instruments } = useMarket();
  const [view, setView] = useState("Prices");
  const [group, setGroup] = useState<Group>("NIFTY50");
  const equities = instruments.filter((i) => i.groups.includes(group)).sort((a, b) => a.name.localeCompare(b.name));
  const shares = equities.filter((i) => !onlyOnNse(i.symbol));
  const views = (
    <div className="flex" role="group" aria-label="View">
      {["Prices", "News"].map((name) => <button key={name} type="button" aria-pressed={view === name} onClick={() => setView(name)} className="control">{name}</button>)}
    </div>
  );
  return (
    <div className="wrap mt-4">
      <h1 className="text-3xl font-semibold">Market</h1>
      <div className="mt-5 grid gap-x-16 gap-y-10 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
        <figure className="min-w-0">
          <OutsideFrame title="Chart of the BSE Sensex" what="chart" className="h-[26rem]" src={sensexChart} />
          <figcaption className="mt-2 text-sm text-soft">The Sensex at the end of each day, by <TradingView path="symbols/BSE-SENSEX/" /></figcaption>
        </figure>
        <section aria-labelledby="newest" className="min-w-0">
          <h2 id="newest" className="text-2xl font-semibold">Newest alerts</h2>
          <div className="mt-2"><StoryList most={3} /></div>
        </section>
      </div>
      {view === "News" ? <ToneBoard views={views} /> : (
        <section aria-labelledby="shares" className="mt-14">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="shares" className="text-2xl font-semibold">{GROUPS[group]} shares</h2>
            <div className="flex flex-wrap gap-2">
              <select aria-label="Which shares" value={group} onChange={(e) => setGroup(e.target.value as Group)} className="control">
                {Object.entries(GROUPS).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
              </select>
              {views}
            </div>
          </div>
          <p className="mt-1 text-soft">Closing prices on the Bombay exchange, from <TradingView path="markets/stocks-india/" />. They can be one or two trading days old.
            {equities.filter((i) => onlyOnNse(i.symbol)).map((i) => <span key={i.symbol}> <Link href={`/stock/${i.symbol}`} className="underline underline-offset-4">{i.name}</Link> is missing, because its shares trade only on the NSE.</span>)}
          </p>
          {shares.length > 0 && (
            <OutsideFrame key={group} title={`Closing prices of the ${GROUPS[group]} shares`} what="prices" className="mt-4" height={tableHeight(shares.length)} src={priceTable(GROUPS[group], shares, location.origin)} />
          )}
        </section>
      )}
    </div>
  );
}
