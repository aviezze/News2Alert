"use client";

import Link from "next/link";
import { headline, onDay } from "@/lib/alerts";
import { formatTime } from "@/lib/format";
import { stockPath } from "@/lib/news";
import { useMarket } from "./MarketProvider";
import { SeverityMark } from "./SeverityMark";

/** Nothing at all on a quiet day. */
export function TodaysMoves() {
  const { shocks, status, instruments } = useMarket();
  const today = onDay(shocks, status?.day.date);
  if (today.length === 0) return null;
  const nameOf = (symbol: string) => instruments.find((i) => i.symbol === symbol)?.name ?? symbol;
  return (
    <section aria-labelledby="moves" className="mt-10">
      <div className="mb-3 flex items-baseline justify-between gap-4">
        <h2 id="moves" className="text-2xl font-semibold">Sudden moves</h2>
        <Link href="/alerts" className="text-soft hover:text-ink">{today.length > 3 ? `All ${today.length} alerts` : "Details"}</Link>
      </div>
      <ul className="grid gap-3 md:grid-cols-3">
        {today.slice(0, 3).map((s) => (
          <li key={s.id} className="panel p-4">
            <p className="flex justify-between gap-4 text-sm text-soft"><span>{formatTime(s.started_at)}</span><SeverityMark severity={s.severity} /></p>
            <p className="mt-1"><Link href={stockPath(s.symbol)} className="text-lg hover:underline">{headline(s, nameOf(s.symbol))}</Link></p>
          </li>
        ))}
      </ul>
    </section>
  );
}
