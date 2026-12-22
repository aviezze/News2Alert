"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { formatPrice, NOTHING } from "@/lib/format";
import type { Backtest, Profile } from "@/lib/types";
import { getJson, useMarket } from "./MarketProvider";
import { ProfilePicker } from "./ProfilePicker";
import { overall } from "@/lib/signals";
import { useSignals } from "./useSignals";
import { WorthChart } from "./WorthChart";

const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toLocaleString("en-IN")}`;
const date = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });

export function BacktestDesk() {
  const { instruments, epoch } = useMarket();
  const [symbol, setSymbol] = useState(useSearchParams().get("symbol") ?? "RELIANCE");
  const [years, setYears] = useState(3);
  const [chart, setChart] = useState(50);
  const [forecast, setForecast] = useState(20);
  const [profile, setProfile] = useState<Profile>("moderate");
  const [result, setResult] = useState<Backtest | null | "none">(null);
  useEffect(() => {
    if (epoch === 0) return;
    let current = true;
    const query = new URLSearchParams({ symbol, years: String(years), chart: String(chart), forecast: String(forecast), profile });
    const soon = setTimeout(() => void getJson<Backtest>(`/api/backtest?${query}`).then((r) => { if (current) setResult(r ?? "none"); }), 250);
    return () => { current = false; clearTimeout(soon); };
  }, [symbol, years, chart, forecast, profile, epoch]);
  const { signals } = useSignals();
  const shares = instruments.filter((i) => i.kind === "equity" && i.priced).sort((a, b) => a.name.localeCompare(b.name));
  const r = result === "none" ? null : result;
  const facts: [string, string, string][] = r ? [
    ["Gain or loss", `${signed(r.strategy_return)}%`, `${signed(r.hold_return)}%`],
    ["Deepest fall", `${signed(r.strategy_fall)}%`, `${signed(r.hold_fall)}%`],
    ["Sharpe ratio", r.strategy_sharpe?.toString() ?? NOTHING, r.hold_sharpe?.toString() ?? NOTHING],
    ["Time invested", `${r.time_invested}%`, "100%"],
  ] : [];
  return (
    <div className="wrap mt-4">
      <h1 className="text-3xl font-semibold">Backtest</h1>
      <p className="mt-2 max-w-[70ch] text-soft">What ₹1,00,000 would have become by following the signals. It pays STT, stamp duty, exchange fees, GST and a small price gap on every trade. News is not part of it, because old news was not recorded.</p>
      <div className="mt-6 flex flex-wrap items-end gap-x-3 gap-y-4">
        <select aria-label="Share" value={symbol} onChange={(e) => setSymbol(e.target.value)} className="control max-w-64">{shares.map((i) => <option key={i.symbol} value={i.symbol}>{i.name}</option>)}</select>
        <select aria-label="Period" value={years} onChange={(e) => setYears(Number(e.target.value))} className="control">{[1, 3, 5, 7].map((n) => <option key={n} value={n}>{n === 1 ? "Last year" : `Last ${n} years`}</option>)}</select>
        <ProfilePicker value={profile} onChange={setProfile} />
        <Slider name="Weight of the chart" value={chart} set={setChart} />
        <Slider name="Weight of the price model" value={forecast} set={setForecast} />
      </div>
      {result === "none" && <p className="panel mt-6 max-w-[72ch] px-4 py-2.5">No past prices to test yet. They are ready about five minutes after a first start with live data.</p>}
      {r && (
        <>
          <p className="mt-8 mb-4 text-xl">{r.trades.length === 0 ? "The signals never bought, so nothing was gained or lost." : r.strategy_return > r.hold_return ? "The signals did better than just holding this share." : "Just holding this share did better than the signals."}</p>
          {overall(signals) && <p className="-mt-2 mb-5 text-soft">{overall(signals)}</p>}
          <WorthChart result={r} />
          <table className="mt-6 w-full max-w-xl text-left">
            <thead className="text-sm text-soft"><tr><th className="py-1.5 font-normal" /><th className="font-normal">Signals</th><th className="font-normal">Just holding</th></tr></thead>
            <tbody className="divide-y divide-line">{facts.map(([name, a, b]) => <tr key={name}><th className="py-1.5 font-normal text-soft">{name}</th><td>{a}</td><td>{b}</td></tr>)}</tbody>
          </table>
          <p className="mt-3 text-sm text-soft">The signals paid ₹{r.costs.toLocaleString("en-IN")} in costs. One share over one period proves little, and choosing the best weights afterwards makes any result look better than it was.</p>
          {r.trades.length > 0 && (
            <details className="mt-5" open={r.trades.length <= 8}>
              <summary className="cursor-pointer py-1 text-lg font-semibold">{r.trades.length} {r.trades.length === 1 ? "trade" : "trades"}</summary>
              <ul className="mt-1 divide-y divide-line">
                {[...r.trades].reverse().map((t) => (
                  <li key={t.bought} className="flex flex-wrap justify-between gap-x-6 py-2">
                    <span>{date(t.bought)} at ₹{formatPrice(t.buy_price)}, {t.sold ? `sold ${date(t.sold)}` : "still held"} at ₹{formatPrice(t.sell_price)}</span>
                    <span className={t.profit >= 0 ? "text-up-text" : "text-down-text"}>{t.profit >= 0 ? "+" : "−"}₹{Math.abs(Math.round(t.profit)).toLocaleString("en-IN")}</span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </div>
  );
}

function Slider({ name, value, set }: { name: string; value: number; set: (v: number) => void }) {
  return (
    <label className="text-sm text-soft">{name}: <span className="text-ink">{value}</span>
      <input type="range" min={0} max={100} step={5} value={value} onChange={(e) => set(Number(e.target.value))} className="mt-1 block w-48 accent-straw" />
    </label>
  );
}
