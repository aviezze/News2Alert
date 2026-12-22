"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { formatPrice } from "@/lib/format";
import { ACTIONS, accuracyText, COLOUR, signalNotice, trust } from "@/lib/signals";
import type { SignalHistory } from "@/lib/types";
import { getJson } from "./MarketProvider";
import { ProfilePicker } from "./ProfilePicker";
import { useSignals } from "./useSignals";

const day = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });

export function SignalCard({ symbol, name }: { symbol: string; name: string }) {
  const { profile, choose, signals } = useSignals();
  const signal = signals?.items.find((s) => s.symbol === symbol);
  const [past, setPast] = useState<SignalHistory | null>(null);
  const ready = signal !== undefined;
  useEffect(() => {
    if (!ready) return;
    let current = true;
    void getJson<SignalHistory>(`/api/signals/${encodeURIComponent(symbol)}/history?profile=${profile}`).then((h) => { if (current) setPast(h); });
    return () => { current = false; };
  }, [symbol, profile, ready]);
  if (!signals) return null;

  return (
    <section aria-labelledby="signal" className="mt-10">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="signal" className="text-2xl font-semibold">Signal for the next week</h2>
        <ProfilePicker value={profile} onChange={choose} />
      </div>
      {!signal ? <p className="panel mt-3 px-4 py-2.5">{signalNotice(signals) ?? `There are not enough past prices for ${name} yet.`}</p> : (
        <>
          <p className="mt-3 flex flex-wrap items-baseline gap-x-4">
            <strong className={`text-3xl font-semibold ${COLOUR[ACTIONS[signal.action].way]}`}>{ACTIONS[signal.action].name}</strong>
            <span className="text-soft">Score {signal.score.toFixed(0)}, from −100 to 100</span>
          </p>
          {trust(signal) && <p className="mt-2 max-w-[62ch]">{trust(signal)}</p>}
          {signal.stop !== null && signal.target !== null && (
            <p className="mt-2 text-soft">Possible stop-loss ₹{formatPrice(signal.stop)}, target ₹{formatPrice(signal.target)}. These are two and three average daily ranges away.</p>
          )}
          <h3 className="mt-5 font-semibold">Why?</h3>
          <ul className="mt-1.5 space-y-1.5">
            {signal.reasons.map((r) => (
              <li key={r.text} className="flex gap-3">
                <span className={`w-9 shrink-0 text-right ${r.points > 0 ? "text-up-text" : "text-down-text"}`}>{r.points > 0 ? "+" : "−"}{Math.abs(r.points).toFixed(0)}</span>
                <span>{r.text}</span>
              </li>
            ))}
          </ul>
          {accuracyText(signals) && <p className="mt-4 max-w-[68ch] text-sm text-soft">{accuracyText(signals)}</p>}
          {past && past.judged > 0 && (
            <details className="mt-4">
              <summary className="cursor-pointer py-1">Past year: {past.right} of {past.judged} signals were right</summary>
              <ul className="mt-2 divide-y divide-line">
                {past.calls.slice(0, 15).map((c) => (
                  <li key={c.day} className="grid grid-cols-[7.5rem_minmax(0,1fr)_auto] gap-3 py-1.5">
                    <span className="text-soft">{day(c.day)}</span>
                    <span>{ACTIONS[c.action].name} at ₹{formatPrice(c.price)}{c.live && ", live"}</span>
                    <span>{c.later === null ? "Not over yet" : `${c.later > 0 ? "+" : c.later < 0 ? "−" : ""}${Math.abs(c.later)}%, ${c.right ? "right" : "wrong"}`}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-sm text-soft">Signals not marked “live” were worked out afterwards from past prices, without news.</p>
            </details>
          )}
          <p className="mt-3 text-sm"><Link href={`/backtest?symbol=${encodeURIComponent(symbol)}`} className="underline">Test these signals on past prices</Link></p>
        </>
      )}
    </section>
  );
}
