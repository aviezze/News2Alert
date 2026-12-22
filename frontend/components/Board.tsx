"use client";

import Link from "next/link";
import { useMemo, useRef, useState } from "react";
import { formatChange, formatPrice, formatTime, formatVolume, NOTHING } from "@/lib/format";
import { stockPath } from "@/lib/news";
import { ORDERS, sortBoard, type Order } from "@/lib/order";
import { useDesk } from "./DeskProvider";
import { useMarket } from "./MarketProvider";
import { Move } from "./Move";
import { Tile } from "./Tile";
import { useTick } from "./useTick";
import { useTradingDay } from "./useTradingDay";

const REORDER_EVERY = 3_000; // tiles that jump every second cannot be read

export function Board() {
  const { instruments, quotes, lines, status } = useMarket();
  const day = useTradingDay();
  const [order, setOrder] = useState<Order>("name");
  const { desk } = useDesk();
  const [mine, setMine] = useState(false);
  const [table, setTable] = useState(false);
  const tick = useTick(REORDER_EVERY);

  const latest = useRef(quotes);
  latest.current = quotes;
  const loaded = Object.keys(quotes).length > 0;
  const rows = useMemo(
    () => sortBoard(instruments.filter((i) => i.kind === "equity" && i.priced && (!mine || desk?.watchlist.includes(i.symbol))), latest.current, order),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [instruments, order, tick, loaded, mine, desk],
  );

  const moves = rows.map((i) => quotes[i.symbol]?.change ?? null).filter((c) => c !== null);
  const rising = moves.filter((c) => c > 0).length;
  const falling = moves.filter((c) => c < 0).length;

  return (
    <section aria-labelledby="board" className="mt-12">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-x-6 gap-y-2">
        <div className="flex flex-wrap items-baseline gap-x-4">
          <h2 id="board" className="text-2xl font-semibold">Nifty 50 shares</h2>
          {moves.length > 0 && <p className="text-soft">{rising} rising, {falling} falling{moves.length < rows.length && `, ${rows.length - moves.length} unavailable`}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-4">
          {(desk?.watchlist.length ?? 0) > 0 && <button type="button" aria-pressed={mine} onClick={() => setMine(!mine)} className="control">My watchlist</button>}
          <label className="flex items-center gap-2 text-soft">
            Sort by
            <select value={order} onChange={(e) => setOrder(e.target.value as Order)} className="control">
              {Object.entries(ORDERS).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
            </select>
          </label>
          <div className="flex" role="group" aria-label="View">
            {["Tiles", "Table"].map((name) => (
              <button key={name} type="button" aria-pressed={table === (name === "Table")} onClick={() => setTable(name === "Table")}
                className="control">
                {name}
              </button>
            ))}
          </div>
        </div>
      </div>

      {table ? (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[46rem] text-right [&_td]:px-3 [&_td]:py-2.5 [&_th]:px-3 [&_th]:py-2">
            <thead className="border-b border-line text-soft [&_th]:font-normal">
              <tr><th className="text-left">Stock</th><th>Price</th><th>Change</th><th>Change %</th><th>Low</th><th>High</th><th>Volume</th><th>Time</th></tr>
            </thead>
            <tbody>
              {rows.map((i) => {
                const q = quotes[i.symbol];
                const price = (v: number | null) => (v === null ? NOTHING : formatPrice(v));
                return (
                  <tr key={i.symbol} className="border-b border-line/60 hover:bg-panel">
                    <th scope="row" className="text-left font-normal"><Link href={stockPath(i.symbol)} className="font-semibold hover:underline">{i.symbol}</Link> <span className="text-soft">{i.name}</span></th>
                    {q ? (
                      <>
                        <td className="font-semibold">₹{formatPrice(q.price)}</td><td>{formatChange(q.change)}</td>
                        <td><Move pct={q.change_pct} /></td><td>{price(q.low)}</td><td>{price(q.high)}</td>
                        <td>{formatVolume(q.volume)}</td><td className="text-soft">{formatTime(q.event_time)}</td>
                      </>
                    ) : <td colSpan={7} className="text-soft">Data unavailable</td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fill,minmax(220px,1fr))]">
          {rows.map((item) => (
            <Tile key={item.symbol} item={item} quote={quotes[item.symbol]} line={lines[item.symbol]}
              lastKnown={status?.unavailable[item.symbol]} from={day?.from ?? 0} to={day?.to ?? 1} />
          ))}
        </ul>
      )}
    </section>
  );
}
