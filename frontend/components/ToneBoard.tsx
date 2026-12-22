"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { formatWhen } from "@/lib/format";
import { stockPath, toneWords } from "@/lib/news";
import type { ShareTone } from "@/lib/types";
import { useDesk } from "./DeskProvider";
import { getJson, useMarket } from "./MarketProvider";

const REFRESH = 60_000;
type Order = "most" | "good" | "bad" | "name";

function useTones(): ShareTone[] | null {
  const { epoch } = useMarket();
  const [tones, setTones] = useState<ShareTone[] | null>(null);
  useEffect(() => {
    if (epoch === 0) return;
    let current = true;
    const load = () => void getJson<ShareTone[]>("/api/tones").then((t) => { if (current && t) setTones(t); });
    load();
    const timer = setInterval(load, REFRESH);
    return () => { current = false; clearInterval(timer); };
  }, [epoch]);
  return tones;
}

/** Every followed share, by what the news says about it. */
export function ToneBoard({ views }: { views?: React.ReactNode }) {
  const { desk } = useDesk();
  const [order, setOrder] = useState<Order>("most");
  const [mine, setMine] = useState(false);
  return (
    <section aria-labelledby="tones" className="mt-14">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="tones" className="text-2xl font-semibold">What the news says</h2>
        <div className="flex flex-wrap gap-2">
          {(desk?.watchlist.length ?? 0) > 0 && <button type="button" aria-pressed={mine} onClick={() => setMine(!mine)} className="control">My watchlist</button>}
          <select aria-label="Order" value={order} onChange={(e) => setOrder(e.target.value as Order)} className="control">
            <option value="most">Most news first</option><option value="good">Best news first</option><option value="bad">Worst news first</option><option value="name">A to Z</option>
          </select>
          {views}
        </div>
      </div>
      <p className="mt-1 text-soft">Headlines and filings of the last two days, for each of the 200 shares.</p>
      <ToneRows only={mine ? desk?.watchlist : undefined} order={order} />
    </section>
  );
}

export function ToneRows({ only, order = "most" }: { only?: string[]; order?: Order }) {
  const { instruments } = useMarket();
  const tones = useTones();
  if (!tones) return <p className="mt-4 text-soft">Getting the news.</p>;
  const names = Object.fromEntries(instruments.map((i) => [i.symbol, i.name]));
  const by: Record<Order, (a: ShareTone, b: ShareTone) => number> = {
    most: (a, b) => b.news.items - a.news.items,
    good: (a, b) => (b.news.score ?? -2) - (a.news.score ?? -2),
    bad: (a, b) => (a.news.score ?? 2) - (b.news.score ?? 2),
    name: () => 0,
  };
  const rows = tones.filter((t) => !only || only.includes(t.symbol))
    .sort((a, b) => by[order](a, b) || (names[a.symbol] ?? a.symbol).localeCompare(names[b.symbol] ?? b.symbol));
  return (
    <ul className="mt-4 divide-y divide-line">
      {rows.map((t) => {
        const way = t.news.score === null || Math.abs(t.news.score) < 0.12 ? "text-soft" : t.news.score > 0 ? "text-up-text" : "text-down-text";
        return (
          <li key={t.symbol} className="grid gap-x-8 gap-y-0.5 py-3 md:grid-cols-[15rem_10rem_minmax(0,1fr)]">
            <Link href={stockPath(t.symbol)} className="font-semibold hover:underline">{names[t.symbol] ?? t.symbol}</Link>
            <p className={way}>{t.news.items === 0 ? <span className="text-soft">No news</span> : toneWords(t.news.score)}</p>
            <p className="min-w-0 text-soft [overflow-wrap:anywhere]">
              {t.newest && <>{t.newest.url ? <a href={t.newest.url} target="_blank" rel="noopener noreferrer nofollow" className="text-ink underline-offset-4 hover:underline">{t.newest.title}</a> : <span className="text-ink">{t.newest.title}</span>} {t.newest.label}, {formatWhen(t.newest.published_at)}</>}
            </p>
          </li>
        );
      })}
    </ul>
  );
}
