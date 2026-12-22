"use client";

import Link from "next/link";
import { type FormEvent, useState } from "react";
import { inWords, KINDS } from "@/lib/desk";
import { formatWhen } from "@/lib/format";
import { stockPath } from "@/lib/news";
import type { Instrument, RuleKind } from "@/lib/types";
import { useDesk } from "./DeskProvider";
import { useMe } from "./Gate";
import { useMarket } from "./MarketProvider";
import { NotifySwitch } from "./NotifySwitch";
import { Tile } from "./Tile";
import { ToneRows } from "./ToneBoard";
import { useTradingDay } from "./useTradingDay";

export function WatchlistDesk() {
  const { instruments, quotes, lines, status } = useMarket();
  const { desk, save } = useDesk();
  const day = useTradingDay();
  const { owner } = useMe();
  const shares = instruments.filter((i) => i.kind === "equity").sort((a, b) => a.name.localeCompare(b.name));
  const names = Object.fromEntries(instruments.map((i) => [i.symbol, i.name]));
  if (!desk) return <div className="wrap mt-4"><h1 className="text-3xl font-semibold">Watchlist</h1><p className="mt-3 text-soft">Getting your watchlist.</p></div>;
  const mine = desk.watchlist.flatMap((s) => instruments.find((i) => i.symbol === s) ?? []);
  return (
    <div className="wrap mt-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-3xl font-semibold">Watchlist</h1>
        <select aria-label="Add a share" value="" className="control" onChange={(e) => void save("PUT", "watchlist", [...desk.watchlist, e.target.value])}>
          <option value="" disabled>Add a share</option>
          {shares.filter((i) => !desk.watchlist.includes(i.symbol)).map((i) => <option key={i.symbol} value={i.symbol}>{i.name}</option>)}
        </select>
      </div>
      {mine.length === 0 ? <p className="mt-4 text-soft">Add the shares you care about, and they will be together here.</p> : !owner ? <ToneRows only={desk.watchlist} /> : (
        <ul className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fill,minmax(220px,1fr))]">
          {mine.filter((i) => i.priced).map((i) => <Tile key={i.symbol} item={i} quote={quotes[i.symbol]} line={lines[i.symbol]} lastKnown={status?.unavailable[i.symbol]} from={day?.from ?? 0} to={day?.to ?? 1} />)}
        </ul>
      )}
      {owner && mine.some((i) => !i.priced) && <ToneRows only={mine.filter((i) => !i.priced).map((i) => i.symbol)} />}

      <div className="mt-12 grid gap-x-16 gap-y-10 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <section aria-labelledby="mine" className="min-w-0">
          <h2 id="mine" className="text-2xl font-semibold">Your alerts</h2>
          <p className="mt-1 text-soft">Each one rings once.{owner && " Prices are delayed, so it can ring up to 20 minutes late."}</p>
          {shares.length > 0 && <NewAlert shares={shares} first={desk.watchlist[0]} />}
          <ul className="mt-5 divide-y divide-line">
            {[...desk.rules].reverse().map((r) => (
              <li key={r.id} className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 py-2">
                <div>
                  <p><Link href={stockPath(r.symbol)} className="font-semibold hover:underline">{names[r.symbol] ?? r.symbol}</Link> {inWords(r)}</p>
                  <p className="text-sm text-soft">{r.fired_at ? `Rang ${formatWhen(r.fired_at)}. ${r.said}` : "Waiting"}</p>
                </div>
                <button type="button" className="control" aria-label={`Remove the alert: ${names[r.symbol]}, ${inWords(r)}`} onClick={() => void save("DELETE", `rules/${r.id}`)}>Remove</button>
              </li>
            ))}
          </ul>
        </section>
        <section aria-labelledby="where">
          <h2 id="where" className="text-2xl font-semibold">Where they arrive</h2>
          <p className="mt-2 text-soft">On every open page{desk.chat ? ` and in Telegram, to ${desk.chat.name}` : ""}{desk.email && ", and by email"}.</p>
          <NotifySwitch />
          <p className="mt-4"><Link href="/account" className="underline underline-offset-4">{desk.chat ? "Change what reaches Telegram" : "Connect Telegram"}</Link></p>
        </section>
      </div>
    </div>
  );
}

function NewAlert({ shares, first }: { shares: Instrument[]; first?: string }) {
  const { save } = useDesk();
  const [symbol, setSymbol] = useState(first ?? shares[0]!.symbol);
  const { owner } = useMe();
  const kinds = Object.entries(KINDS).filter(([k]) => (owner && shares.find((i) => i.symbol === symbol)?.priced) || k.startsWith("news"));
  const [chosen, setKind] = useState<RuleKind>(owner ? "price_above" : "news_bad");
  const kind = kinds.some(([k]) => k === chosen) ? chosen : "news_bad";
  const [value, setValue] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const unit = KINDS[kind].unit;
  async function add(event: FormEvent) {
    event.preventDefault();
    const wrong = await save("POST", "rules", { symbol, kind, value: unit ? Number(value) : null });
    setProblem(wrong);
    if (!wrong) setValue("");
  }
  return (
    <form onSubmit={add} className="mt-4 flex flex-wrap items-center gap-2">
      <select aria-label="Share" value={symbol} onChange={(e) => setSymbol(e.target.value)} className="control max-w-60">{shares.map((i) => <option key={i.symbol} value={i.symbol}>{i.name}</option>)}</select>
      <select aria-label="When" value={kind} onChange={(e) => setKind(e.target.value as RuleKind)} className="control">{kinds.map(([k, { name }]) => <option key={k} value={k}>{name}</option>)}</select>
      {unit && <input aria-label={unit === "₹" ? "Price in rupees" : "Score out of 100"} type="number" required min={unit === "₹" ? 0.05 : 1} max={unit === "₹" ? 10_000_000 : 100} step={unit === "₹" ? 0.05 : 1} value={value} onChange={(e) => setValue(e.target.value)} placeholder={unit === "₹" ? "₹" : "1 to 100"} className="control w-32 !cursor-text !bg-raised !text-ink" />}
      <button type="submit" className="control !bg-line !text-ink">Add alert</button>
      {problem && <p role="alert" className="w-full text-down-text">{problem}</p>}
    </form>
  );
}
