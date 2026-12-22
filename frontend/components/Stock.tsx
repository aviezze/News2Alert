"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { formatChange, formatPrice, formatTime, formatVolume, formatWhen, NOTHING } from "@/lib/format";
import { onDay } from "@/lib/alerts";
import { newsNotice, pick } from "@/lib/news";
import type { StockDetails } from "@/lib/types";
import { DayChart } from "./DayChart";
import { useMe } from "./Gate";
import { getJson, useMarket } from "./MarketProvider";
import { direction, Move } from "./Move";
import { NewsList } from "./NewsList";
import { CandleChart } from "./CandleChart";
import { ActivityNote } from "./ActivityNote";
import { AskBox } from "./AskBox";
import { Coming } from "./CalendarDesk";
import { OpenRumours } from "./RumoursDesk";
import { OutsideChart } from "./OutsideChart";
import { StoryList } from "./StoryList";
import { ShockList } from "./ShockList";
import { SignalCard } from "./SignalCard";
import { ToneBar } from "./ToneBar";
import { WatchButton } from "./WatchButton";
import { useNews } from "./useNews";
import { useTradingDay } from "./useTradingDay";

const REFRESH = 60_000; // tone also fades as stories get older

export function Stock({ symbol }: { symbol: string }) {
  const { instruments, quotes, lines, news, status, shocks } = useMarket();
  const day = useTradingDay();
  const [range, setRange] = useState(0); // trading days; 0 is today
  const about = instruments.find((i) => i.symbol === symbol);
  const { owner } = useMe();
  const index = about?.kind === "index";
  const own = owner && about?.priced !== false; // the other shares have TradingView's chart for everyone
  const loading = useNews(index ? "market=true&limit=100" : `symbol=${encodeURIComponent(symbol)}&limit=100`);
  const stories = useMemo(() => pick(news, index ? { market: true } : { symbol }), [news, symbol, index]);
  const details = useDetails(symbol, stories.length, !index);
  const quote = quotes[symbol];
  const moves = onDay(shocks, status?.day.date).filter((s) => s.symbol === symbol);

  if (instruments.length > 0 && !about) {
    return (
      <div className="wrap mt-8">
        <h1 className="text-3xl font-semibold">News2Alert does not follow “{symbol}”</h1>
        <p className="mt-2 text-soft">It follows the 200 shares of the Nifty 50, the Nifty Next 50 and the Nifty Midcap 100, and five indices. <Link href="/" className="text-ink underline">Go to the Market page</Link></p>
      </div>
    );
  }

  const last = status?.unavailable[symbol];
  const problem = status ? newsNotice(status.news) : null;
  const facts: [string, string][] = quote
    ? [["Previous close", quote.prev_close], ["Open", quote.open], ["Low", quote.low], ["High", quote.high]].map(([name, v]): [string, string] => [
        name as string, v === null ? NOTHING : formatPrice(v as number)]).concat(index ? [] : [["Volume", formatVolume(quote.volume)]])
    : [];

  const pct = quote?.change_pct ?? null;
  return (
    <>
      <section aria-labelledby="name" className="wrap mt-4">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <h1 id="name" className="text-3xl font-semibold">{about?.name ?? symbol}</h1>
          {about && !index && <WatchButton symbol={symbol} />}
        </div>
        {about && !index && <p className="mt-0.5 text-soft">{symbol}, {about.sector}</p>}
        {!own ? null : quote ? (
          <>
            <div className="mt-4 flex flex-wrap items-baseline gap-x-5 gap-y-1">
              <p className="text-[clamp(2.5rem,4.5vw,3.5rem)] leading-none font-semibold">{!index && "₹"}{formatPrice(quote.price)}</p>
              <p className="text-lg"><Move pct={pct} /> <span className="text-soft">{formatChange(quote.change)}</span></p>
            </div>
            <p className="mt-2 text-soft">{quote.quality === "DEMO" ? "Demo price" : quote.quality === "DELAYED" ? "Delayed price" : "Price"} at <span className="text-straw">{formatTime(quote.event_time)}</span>{quote.note && `. ${quote.note}`}</p>
          </>
        ) : <p className="mt-4 text-lg">Price data unavailable{last && `. Last price ${formatWhen(last)}`}</p>}
      </section>

      <div className="wrap mt-8 grid gap-x-16 gap-y-10 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
        {!own ? (
          <section aria-label="Chart" className="min-w-0 self-start">
            {about && !index && <OutsideChart symbol={symbol} name={about.name} />}
            <h2 className="mt-10 mb-1 text-2xl font-semibold">Alerts this week</h2>
            <StoryList symbol={symbol} />
          </section>
        ) : <section aria-label="Price" className="min-w-0 self-start">
          {about && !index && (
            <div role="group" aria-label="Period" className="mb-3 flex">
              {([[0, "Today"], [65, "3 months"], [250, "1 year"]] as const).map(([n, name]) => <button key={n} type="button" aria-pressed={range === n} onClick={() => setRange(n)} className="control">{name}</button>)}
            </div>
          )}
          {range > 0 ? <CandleChart symbol={symbol} days={range} quote={quote} /> : <DayChart points={quote ? (lines[symbol] ?? []) : []} prevClose={quote?.prev_close ?? null} from={day?.from ?? 0} to={day?.to ?? 1} way={direction(pct)} news={stories} />}
          {range > 0 && <p className="mt-2 text-sm text-soft">Triangles mark where a buy signal (below) or a sell signal (above) began. Most were worked out afterwards from past prices.</p>}
          {facts.length > 0 && (
            <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-5">
              {facts.map(([name, value]) => <div key={name}><dt className="text-sm text-soft">{name}</dt><dd>{value}</dd></div>)}
            </dl>
          )}
          {about && !index && <SignalCard symbol={symbol} name={about.name} />}
          {moves.length > 0 && (
            <div className="mt-10">
              <h2 className="text-2xl font-semibold">Sudden move today</h2>
              <ShockList shocks={moves} names={{ [symbol]: about?.name ?? symbol }} empty="" />
            </div>
          )}
        </section>}

        <section aria-labelledby="coverage" className="min-w-0">
          {about && !index && <><AskBox key={symbol} symbol={symbol} name={about.name} /><Coming symbol={symbol} /><OpenRumours symbol={symbol} /></>}
          <h2 id="coverage" className="text-2xl font-semibold">{index ? "Market news" : "News"}</h2>
          {problem && <p className="panel mt-3 px-4 py-2.5">{problem}</p>}
          {details && (
            <div className="mt-4 space-y-5">
              <ToneBar name="News and filings" tone={details.news_tone} />
              <ToneBar name="Public posts" tone={details.social_tone} />
              {own && <ActivityNote activity={details.activity} />}
              <p className="text-sm text-soft">This describes how recent headlines and posts read. It is not a view on the share.</p>
            </div>
          )}
          <div className="mt-4">
            {loading === "loading" && stories.length === 0
              ? <p className="py-6 text-soft">Getting stories.</p>
              : <NewsList items={stories} symbol={symbol}
                  empty={loading === "failed" ? "News data unavailable." : `No stories about ${about?.name ?? symbol} yet. New ones appear here on their own.`} />}
          </div>
        </section>
      </div>
    </>
  );
}

function useDetails(symbol: string, stories: number, wanted: boolean): StockDetails | null {
  const { epoch } = useMarket();
  const [details, setDetails] = useState<StockDetails | null>(null);
  useEffect(() => {
    if (epoch === 0 || !wanted) return;
    let current = true;
    const load = () => void getJson<StockDetails>(`/api/stocks/${encodeURIComponent(symbol)}`).then((d) => { if (current) setDetails(d); });
    const soon = setTimeout(load, 300); // several stories may arrive together
    const timer = setInterval(load, REFRESH);
    return () => { current = false; clearTimeout(soon); clearInterval(timer); };
  }, [symbol, stories, epoch, wanted]);
  return details?.symbol === symbol ? details : null;
}
