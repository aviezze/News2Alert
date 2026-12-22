"use client";

import Link from "next/link";
import { useState } from "react";
import { formatWhen } from "@/lib/format";
import { stockPath } from "@/lib/news";
import type { NewsItem, Reading } from "@/lib/types";
import { ToneChip, TONES } from "./ToneChip";

const STEP = 40;
const JUST_NOW = 20_000;

interface Props {
  items: NewsItem[];
  empty: string;
  /** The company whose page this is, so that its own name is not repeated on every row. */
  symbol?: string;
}

export function NewsList({ items, empty, symbol }: Props) {
  const [shown, setShown] = useState(STEP);
  if (items.length === 0) return <p className="panel px-4 py-6">{empty}</p>;
  return (
    <>
      <ul className="@container divide-y divide-line">
        {items.slice(0, shown).map((item) => <Row key={item.id} item={item} symbol={symbol} />)}
      </ul>
      {items.length > shown && (
        <button type="button" onClick={() => setShown(shown + STEP)} className="control mt-4">
          Show more
        </button>
      )}
    </>
  );
}

function Row({ item, symbol }: { item: NewsItem; symbol?: string }) {
  const [fresh] = useState(() => Date.now() - Date.parse(item.seen_at) < JUST_NOW);
  const others = item.symbols.filter((s) => s !== symbol);
  const readings = Object.entries(item.readings).slice(0, 4);
  return (
    <li className={`grid gap-x-6 gap-y-2 py-4 @2xl:grid-cols-[7rem_minmax(0,1fr)_12rem] ${fresh ? "arrived" : ""}`}>
      <time dateTime={item.published_at} className="text-soft">{formatWhen(item.published_at)}</time>
      <div className="min-w-0">
        <p className="max-w-[62ch] text-lg leading-snug [overflow-wrap:anywhere]">
          {item.url
            ? <a href={item.url} target="_blank" rel="noopener noreferrer nofollow" className="underline-offset-4 hover:underline">{item.title}</a>
            : item.title}
        </p>
        <div className="mt-1 flex flex-wrap gap-x-4 text-soft">
          <span>
            {item.author ?? item.label}{item.author && ` on ${item.label}`}
            {item.also.length > 0 && `, also in ${item.also.join(", ")}`}
          </span>
          {others.map((s) => <Link key={s} href={stockPath(s)} className="text-ink hover:underline">{s}</Link>)}
        </div>
        {readings.map(([share, r]) => <ReadingLine key={share} share={readings.length > 1 ? share : null} reading={r} />)}
        {item.routine && <p className="mt-1.5 text-soft">Routine filing: {item.routine.toLowerCase()}.</p>}
        {item.promo.length > 0 && (
          <p className="mt-1.5 text-soft">Promotional wording: {item.promo.join(". ")}. Not counted in the tone.</p>
        )}
      </div>
      <div><ToneChip tone={item.tone} confidence={item.confidence} model={item.model} impact={readings.length === 1 ? readings[0]![1].impact : undefined} /></div>
    </li>
  );
}

const CLAIMS = { official: "", report: "", rumour: "Not confirmed. ", opinion: "An opinion. " };

/** Why the story matters for a share, in Gemini's words. */
function ReadingLine({ share, reading }: { share: string | null; reading: Reading }) {
  const text = CLAIMS[reading.claim] + reading.reason;
  if (!text && !share) return null;
  return (
    <p className="mt-1.5 max-w-[62ch] text-soft [overflow-wrap:anywhere]">
      {share && <><span className="text-ink">{share}</span>, {TONES[reading.tone].name.toLowerCase()}. </>}{text}
    </p>
  );
}
