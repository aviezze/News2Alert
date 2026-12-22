"use client";

import Link from "next/link";
import { useState } from "react";
import { formatDay, formatLongDay, formatWhen } from "@/lib/format";
import { stockPath } from "@/lib/news";
import type { Brief, Told } from "@/lib/types";
import { useDesk } from "./DeskProvider";
import { useMarket } from "./MarketProvider";
import { ToneChip } from "./ToneChip";
import { useAnswer } from "./useAnswer";

const NAMES = { morning: "Morning brief", evening: "Evening brief" };

export function BriefDesk() {
  const briefs = useAnswer<Brief[]>("/api/briefs");
  const [chosen, setChosen] = useState(0);
  const brief = briefs?.[chosen];
  return (
    <div className="wrap mt-4">
      <h1 className="text-3xl font-semibold">{brief ? NAMES[brief.part] : "Brief"}</h1>
      {briefs === undefined ? <p className="py-6 text-soft">Getting the brief.</p>
        : briefs === null ? <p className="panel mt-5 px-4 py-6">Data unavailable.</p>
        : !brief ? <p className="panel mt-5 max-w-[72ch] px-4 py-6">The first one comes on the next trading day, at 8:45 am or 4:30 pm. It is also sent to your Telegram, if you have connected it.</p>
        : (
          <>
            <p className="mt-2 text-soft">{formatLongDay(brief.at)}. News from {formatWhen(brief.since)} to {formatWhen(brief.at)}.</p>
            {briefs.length > 1 && (
              <div role="group" aria-label="Earlier briefs" className="mt-4 flex flex-wrap">
                {briefs.map((b, n) => <button key={b.day + b.part} type="button" aria-pressed={n === chosen} onClick={() => setChosen(n)} className="control">{formatDay(b.at)}, {b.part}</button>)}
              </div>
            )}
            <Contents brief={brief} />
          </>
        )}
    </div>
  );
}

function Contents({ brief }: { brief: Brief }) {
  const { instruments } = useMarket();
  const { desk } = useDesk();
  const names = Object.fromEntries(instruments.map((i) => [i.symbol, i.name]));
  const own = [...brief.stories, ...brief.more].filter((s) => desk?.watchlist.includes(s.symbol));
  const others = brief.stories.filter((s) => !own.includes(s));
  const nameOf = (symbol: string) => <Link href={stockPath(symbol)} className="font-semibold hover:underline">{names[symbol] ?? symbol}</Link>;
  return (
    <>
      {brief.overview && (
        <div className="panel mt-6 max-w-[76ch] px-5 py-4">
          <p className="text-lg leading-relaxed">{brief.overview}</p>
          <p className="mt-2 text-sm text-soft">Written by Gemini from the items below. It can be wrong.</p>
        </div>
      )}
      <div className="mt-8 grid gap-x-16 gap-y-12 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="min-w-0 space-y-12">
          {own.length > 0 && <Part title="Your shares"><Stories stories={own} nameOf={nameOf} /></Part>}
          <Part title={own.length > 0 ? "Everything else" : "News and filings"}>{others.length > 0 ? <Stories stories={others} nameOf={nameOf} /> : <p className="mt-2 text-soft">Nothing important came out.</p>}</Part>
        </div>
        <div className="space-y-12">
          <Part title="Coming up">
            {brief.dates.length > 0 ? <ul className="mt-3 space-y-2">{brief.dates.map((e) => <li key={e.symbol + e.kind + e.day}>{nameOf(e.symbol)} <span className="text-soft">{e.title}, {formatDay(`${e.day}T12:00:00+05:30`)}</span></li>)}</ul>
              : <p className="mt-2 text-soft">Nothing announced for the next three days.</p>}
          </Part>
          {brief.rumours.length > 0 && <Part title="Unconfirmed reports"><ul className="mt-3 space-y-3">{brief.rumours.map((r) => <li key={r.id}>{nameOf(r.symbol)} <span className="text-soft">{r.reports[0]!.title}</span></li>)}</ul></Part>}
          {brief.answered.length > 0 && <Part title="Answered by the company"><ul className="mt-3 space-y-3">{brief.answered.map((r) => <li key={r.id}>{nameOf(r.symbol)} <span className="text-soft">{r.answer!.title}</span></li>)}</ul></Part>}
        </div>
      </div>
    </>
  );
}

const Part = ({ title, children }: { title: string; children: React.ReactNode }) => <section><h2 className="text-2xl font-semibold">{title}</h2>{children}</section>;

function Stories({ stories, nameOf }: { stories: Told[]; nameOf: (symbol: string) => React.ReactNode }) {
  return (
    <ul className="@container divide-y divide-line">
      {stories.map((s) => (
        <li key={s.symbol + s.title} className="grid gap-x-6 gap-y-1.5 py-4 @2xl:grid-cols-[minmax(0,1fr)_11rem]">
          <div className="min-w-0">
            {nameOf(s.symbol)}
            <p className="max-w-[62ch] text-lg leading-snug [overflow-wrap:anywhere]">{s.url ? <a href={s.url} target="_blank" rel="noopener noreferrer nofollow" className="underline-offset-4 hover:underline">{s.title}</a> : s.title}</p>
            {(s.note || s.reason) && <p className="mt-1 max-w-[62ch] text-soft">{s.note && <span className="text-ink">{s.note}</span>} {s.reason}</p>}
            <p className="mt-1 text-sm text-soft">{s.label}, {formatWhen(s.published_at)}</p>
          </div>
          <div><ToneChip tone={s.tone} confidence={1} model={s.impact === null ? "words" : "gemini"} impact={s.impact ?? undefined} /></div>
        </li>
      ))}
    </ul>
  );
}
