"use client";

import Link from "next/link";
import { formatChange, formatDay, formatPrice, formatTime, formatWhen } from "@/lib/format";
import { stockPath } from "@/lib/news";
import { DayChart } from "./DayChart";
import { useMarket } from "./MarketProvider";
import { direction, Move } from "./Move";
import { useTradingDay } from "./useTradingDay";

/** The Nifty and its day, with the other indices beside it. */
export function IndexRow() {
  const { instruments, quotes, lines, status } = useMarket();
  const day = useTradingDay();
  const [lead, ...others] = instruments.filter((i) => i.kind === "index");
  const quote = lead && quotes[lead.symbol];
  const last = (symbol: string) => status?.unavailable[symbol];
  const latest = Object.values(quotes).reduce((max, q) => Math.max(max, Date.parse(q.event_time)), 0);

  return (
    <section aria-label="Indices" className="mt-4 grid min-h-96 gap-x-16 gap-y-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
      {lead && (
        <div className="min-w-0">
          <h2 className="text-lg text-soft"><Link href={stockPath(lead.symbol)} className="hover:text-ink">{lead.name}</Link></h2>
          {quote ? (
            <div className="mt-1 flex flex-wrap items-baseline gap-x-5 gap-y-1">
              <p className="text-[clamp(2.75rem,5vw,4rem)] leading-none font-semibold">{formatPrice(quote.price)}</p>
              <p className="text-lg"><Move pct={quote.change_pct} /> <span className="text-soft">{formatChange(quote.change)} points</span></p>
            </div>
          ) : (
            <p className="mt-2 text-lg">Data unavailable{last(lead.symbol) && `. Last price ${formatWhen(last(lead.symbol)!)}`}</p>
          )}
          <div className="mt-6">
            <DayChart points={quote ? (lines[lead.symbol] ?? []) : []} prevClose={quote?.prev_close ?? null} from={day?.from ?? 0} to={day?.to ?? 1}
              way={direction(quote?.change_pct ?? null)} height={250} />
          </div>
        </div>
      )}
      <div className="min-w-0">
        {day && latest > 0 && (
          <p className="text-soft">{formatDay(day.from)}. {status?.data_mode === "demo" ? "Demo" : "Delayed"} prices as of <span className="text-straw">{formatTime(latest)}</span></p>
        )}
        <ul className="mt-3 divide-y divide-line">
          {others.map((item) => {
            const q = quotes[item.symbol];
            return (
              <li key={item.symbol} className="py-3.5">
                <div className="flex items-baseline justify-between gap-4">
                  <h3><Link href={stockPath(item.symbol)} className="hover:underline">{item.name}</Link></h3>
                  {q ? <p className="text-lg font-semibold">{formatPrice(q.price)}</p> : <p className="text-soft">Data unavailable</p>}
                </div>
                {q
                  ? <div className="flex items-baseline justify-between gap-4 text-sm text-soft"><span>{q.note}</span><Move pct={q.change_pct} className="text-base" /></div>
                  : last(item.symbol) && <p className="text-right text-sm text-soft">Last price {formatWhen(last(item.symbol)!)}</p>}
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
