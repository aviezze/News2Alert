"use client";

import Link from "next/link";
import { formatWhen } from "@/lib/format";
import { stockPath } from "@/lib/news";
import { DIRECTION } from "@/lib/people";
import type { Story } from "@/lib/types";
import { useMarket } from "./MarketProvider";
import { SeverityMark } from "./SeverityMark";

export function StoryList({ symbol, most }: { symbol?: string; most?: number }) {
  const { stories, storiesLoaded, instruments } = useMarket();
  const names = Object.fromEntries(instruments.map((i) => [i.symbol, i.name]));
  const all = Object.values(stories).filter((s) => !symbol || s.symbol === symbol).sort((a, b) => Date.parse(b.published_at) - Date.parse(a.published_at));
  if (all.length === 0) return <p className="panel px-4 py-6">{!storiesLoaded ? "Getting alerts." : symbol ? "None this week." : "No alerts this week yet. New ones appear here by themselves."}</p>;
  return <Stories stories={all.slice(0, most)} names={symbol ? {} : names} linked />;
}

const COLOUR = { 1: "text-up-text", "-1": "text-down-text", 0: "text-soft" } as const;

export function Stories({ stories, names, linked = false }: { stories: Story[]; names: Record<string, string>; linked?: boolean }) {
  return (
    <ul className="@container divide-y divide-line">
      {stories.map((s) => (
        <li key={s.id} className="grid gap-x-6 gap-y-1 py-4 @xl:grid-cols-[7rem_minmax(0,1fr)_9.5rem]">
          <time dateTime={s.published_at} className="text-soft">{formatWhen(s.published_at)}</time>
          <div className="min-w-0">
            {names[s.symbol] && <h3 className="font-semibold">{linked ? <Link href={stockPath(s.symbol)} className="hover:underline">{names[s.symbol]}</Link> : names[s.symbol]}</h3>}
            <p className="max-w-[62ch] text-lg leading-snug [overflow-wrap:anywhere]">
              {s.url ? <a href={s.url} target="_blank" rel="noopener noreferrer nofollow" className="underline-offset-4 hover:underline">{s.title}</a> : s.title}
            </p>
            <p className="mt-1 text-soft">{s.label}. {s.reasons[0]}</p>
          </div>
          <div className="flex gap-x-5 @xl:block">
            <SeverityMark severity={s.severity} />
            <p className={COLOUR[s.direction]}>{DIRECTION[s.direction]}</p>
          </div>
        </li>
      ))}
    </ul>
  );
}
