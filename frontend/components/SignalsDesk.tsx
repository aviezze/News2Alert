"use client";

import Link from "next/link";
import { useState } from "react";
import { formatPrice } from "@/lib/format";
import { stockPath } from "@/lib/news";
import { ACTIONS, accuracyText, COLOUR, overall, signalNotice } from "@/lib/signals";
import { useMarket } from "./MarketProvider";
import { ProfilePicker } from "./ProfilePicker";
import { useSignals } from "./useSignals";

export function SignalsDesk() {
  const { instruments } = useMarket();
  const { profile, choose, signals } = useSignals();
  const [only, setOnly] = useState<"" | "up" | "flat" | "down">("");
  const names = Object.fromEntries(instruments.map((i) => [i.symbol, i.name]));
  const shown = signals?.items.filter((s) => !only || ACTIONS[s.action].way === only) ?? [];
  const problem = signals && signalNotice(signals);
  return (
    <div className="wrap mt-4">
      <h1 className="text-3xl font-semibold">Signals</h1>
      <p className="mt-2 max-w-[68ch] text-soft">A score for each share for about a week ahead, from its chart, a price model, recent news and unusual activity.</p>
      {signals && accuracyText(signals) && <p className="panel mt-5 max-w-[78ch] px-4 py-3">{accuracyText(signals)} {overall(signals)}</p>}
      <div className="mt-7 flex flex-wrap gap-2">
        <ProfilePicker value={profile} onChange={choose} />
        <select aria-label="Signal" value={only} onChange={(e) => setOnly(e.target.value as typeof only)} className="control">
          <option value="">All signals</option><option value="up">Buy signals</option><option value="flat">Hold or avoid</option><option value="down">Sell signals</option>
        </select>
      </div>
      {problem && <p className="panel mt-5 max-w-[72ch] px-4 py-2.5">{problem}</p>}
      <ul className="mt-4 divide-y divide-line">
        {shown.map((s) => (
          <li key={s.symbol} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-6 gap-y-1 py-3 md:grid-cols-[14rem_8rem_4rem_minmax(0,1fr)]">
            <span><Link href={stockPath(s.symbol)} className="font-semibold hover:underline">{names[s.symbol] ?? s.symbol}</Link> <span className="text-soft">₹{formatPrice(s.price)}</span></span>
            <span className={`text-right md:text-left ${COLOUR[ACTIONS[s.action].way]}`}>{ACTIONS[s.action].name}</span>
            <span className="hidden text-soft md:block">{s.score.toFixed(0)}</span>
            <span className="col-span-2 text-soft md:col-span-1">{s.reasons[0]?.text}</span>
          </li>
        ))}
      </ul>
      {signals && !problem && shown.length === 0 && <p className="py-6 text-soft">No share has this signal now.</p>}
    </div>
  );
}
