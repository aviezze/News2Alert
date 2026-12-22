"use client";

import Link from "next/link";
import { memo } from "react";
import { formatPrice, formatWhen } from "@/lib/format";
import { stockPath } from "@/lib/news";
import type { Instrument, Point, Quote } from "@/lib/types";
import { direction, Move } from "./Move";
import { Sparkline } from "./Sparkline";

interface Props {
  item: Instrument;
  quote: Quote | undefined;
  line: Point[] | undefined;
  lastKnown: string | null | undefined;
  from: number;
  to: number;
}

export const Tile = memo(function Tile({ item, quote, line, lastKnown, from, to }: Props) {
  return (
    <li className="panel flex min-w-0 flex-col p-4">
      <h3 className="truncate" title={item.name}><Link href={stockPath(item.symbol)} className="hover:underline">{item.name}</Link></h3>
      {quote ? (
        <>
          <div className="mt-0.5 mb-3 flex flex-wrap items-baseline justify-between gap-x-3">
            <p className="text-lg font-semibold">₹{formatPrice(quote.price)}</p>
            <Move pct={quote.change_pct} />
          </div>
          <Sparkline points={line ?? []} prevClose={quote.prev_close} from={from} to={to} way={direction(quote.change_pct)} />
          {quote.note && <p className="mt-2 text-sm text-soft">{quote.note}</p>}
        </>
      ) : (
        <div className="flex flex-1 flex-col justify-center py-3 text-soft">
          <p>Data unavailable</p>
          {lastKnown && <p className="text-sm">Last price {formatWhen(lastKnown)}</p>}
        </div>
      )}
    </li>
  );
});
