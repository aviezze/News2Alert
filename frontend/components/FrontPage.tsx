"use client";

import { useEffect, useState } from "react";
import type { Me } from "@/lib/people";
import type { Story } from "@/lib/types";
import { Disclaimer } from "./Disclaimer";
import { getJson } from "./MarketProvider";
import { SignIn } from "./SignIn";
import { Stories } from "./StoryList";

interface Front { shares: number; names: Record<string, string>; stories: Story[]; stories_today: number }

const FACTS: [string, string][] = [
  ["What it reads", "Headlines, exchange filings, RBI and SEBI notices, and public posts about the Nifty 50, the Nifty Next 50 and the Nifty Midcap 100."],
  ["What you get", "An alert here and on Telegram when something important comes out about your shares. A brief every morning and evening, a calendar of results, a rumour tracker, and prices and charts from TradingView."],
  ["What it leaves out", "Tips. It never tells you to buy or sell, and it shows no targets."],
];

export function FrontPage({ me }: { me: Me }) {
  const [front, setFront] = useState<Front | null>(null);
  useEffect(() => { void getJson<Front>("/api/front").then(setFront); }, []);
  return (
    <div className="flex min-h-dvh flex-col">
      <main className="wrap flex-1 pb-20">
        <p className="py-5 text-xl font-semibold">News2Alert</p>
        <div className="grid items-start gap-x-20 gap-y-12 pt-[clamp(1rem,7vh,5rem)] lg:grid-cols-[minmax(0,1fr)_22rem]">
          <div>
            <h1 className="max-w-[14ch] text-[clamp(2.5rem,6vw,4.5rem)] leading-[1.04] font-semibold text-balance">Hear the news that moves shares</h1>
            <p className="mt-5 max-w-[44ch] text-xl text-soft">Alerts on 200 large and mid-sized companies on NSE and BSE, as the news comes out.</p>
          </div>
          <div className="panel p-6"><SignIn me={me} /></div>
        </div>

        {front && front.stories.length > 0 && (
          <section aria-labelledby="latest" className="mt-20">
            <h2 id="latest" className="mb-1 text-2xl font-semibold">Alerts sent lately</h2>
            <Stories stories={front.stories} names={front.names} />
          </section>
        )}

        <dl className="mt-20 max-w-3xl divide-y divide-line">
          {FACTS.map(([name, text]) => (
            <div key={name} className="grid gap-x-8 gap-y-1 py-4 sm:grid-cols-[11rem_minmax(0,1fr)]"><dt className="font-semibold">{name}</dt><dd className="max-w-[56ch] text-soft">{text}</dd></div>
          ))}
        </dl>
      </main>
      <Disclaimer />
    </div>
  );
}
