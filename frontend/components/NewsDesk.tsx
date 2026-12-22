"use client";

import { useMemo, useState } from "react";
import { newsNotice, pick } from "@/lib/news";
import type { NewsKind, Tone } from "@/lib/types";
import { useMarket } from "./MarketProvider";
import { NewsList } from "./NewsList";
import { useNews } from "./useNews";

const KINDS: [NewsKind | "", string][] = [["", "Everything"], ["news", "News"], ["filing", "Exchange filings"], ["official", "RBI and SEBI"], ["social", "Public posts"]];
const TONE_NAMES: [Tone | "", string][] = [["", "Any tone"], ["BULLISH", "Bullish"], ["BEARISH", "Bearish"], ["NEUTRAL", "Neutral"], ["MIXED", "Mixed"]];

export function NewsDesk() {
  const { news, status } = useMarket();
  const [kind, setKind] = useState<NewsKind | "">("");
  const [tone, setTone] = useState<Tone | "">("");
  const [routine, setRoutine] = useState(false);
  const loading = useNews(`limit=200${kind && `&kind=${kind}`}${routine ? "&routine=true" : ""}`);
  const items = useMemo(() => pick(news, { kind: kind || undefined, tone: tone || undefined, routine }), [news, kind, tone, routine]);
  const problem = status ? newsNotice(status.news) : null;

  return (
    <div className="wrap mt-4">
      <h1 className="text-3xl font-semibold">News</h1>
      {problem && <p className="panel mt-5 max-w-[72ch] px-4 py-2.5">{problem}</p>}
      <div className="mt-4 mb-3 flex flex-wrap items-center gap-3">
        <div className="flex flex-wrap" role="group" aria-label="Kind of story">
          {KINDS.map(([key, name]) => (
            <button key={key} type="button" aria-pressed={kind === key} onClick={() => setKind(key)}
              className="control">
              {name}
            </button>
          ))}
        </div>
        <select aria-label="Tone" value={tone} onChange={(e) => setTone(e.target.value as Tone | "")} className="control">
          {TONE_NAMES.map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select>
        <label className="flex items-center gap-2 text-soft"><input type="checkbox" checked={routine} onChange={(e) => setRoutine(e.target.checked)} className="size-4 accent-straw" />Show routine filings</label>
      </div>
      <NewsList key={kind + tone} items={items}
        empty={loading === "loading" ? "Getting stories." : loading === "failed" ? "News data unavailable." : "Nothing here yet. New stories appear on their own."} />
    </div>
  );
}
