"use client";

import { type PointerEvent, useEffect, useMemo, useRef, useState } from "react";
import { type Candle, withToday } from "@/lib/candles";
import { formatPrice } from "@/lib/format";
import { ACTIONS } from "@/lib/signals";
import type { Quote, SignalHistory } from "@/lib/types";
import { getJson, useMarket } from "./MarketProvider";

const H = 320, AXIS = 22, RIGHT = 76;
const say = (day: string, year = true) => new Date(`${day}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", ...(year && { year: "numeric" }) });

/** Daily candles, with a mark under or over each day a signal to buy or sell began. */
export function CandleChart({ symbol, days, quote }: { symbol: string; days: number; quote?: Quote }) {
  const { epoch } = useMarket();
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [past, setPast] = useState<Candle[] | null>(null);
  const [calls, setCalls] = useState<SignalHistory["calls"]>([]);
  const [at, setAt] = useState<number | null>(null);
  useEffect(() => {
    const watch = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    if (box.current) watch.observe(box.current);
    return () => watch.disconnect();
  }, []);
  useEffect(() => {
    if (epoch === 0) return;
    let current = true;
    const name = encodeURIComponent(symbol);
    void getJson<Candle[]>(`/api/candles?symbol=${name}&days=${days}`).then((c) => { if (current) setPast(c ?? []); });
    void getJson<SignalHistory>(`/api/signals/${name}/history`).then((h) => { if (current) setCalls(h?.calls ?? []); });
    return () => { current = false; };
  }, [symbol, days, epoch]);
  const candles = useMemo(() => withToday(past ?? [], quote), [past, quote]);

  const plotW = Math.max(1, width - RIGHT), plotH = H - AXIS;
  const top = Math.max(...candles.map((c) => c.high)), bottom = Math.min(...candles.map((c) => c.low));
  const step = plotW / Math.max(1, candles.length);
  const body = Math.max(1, Math.min(9, step * 0.64));
  const x = (i: number) => (i + 0.5) * step;
  const y = (v: number) => 16 + ((top - v) / (top - bottom || 1)) * (plotH - 32);
  const marks = calls.flatMap((c) => { const i = candles.findIndex((k) => k.day === c.day); return i < 0 ? [] : [{ i, up: ACTIONS[c.action].way === "up", action: c.action }]; });
  const months = candles.flatMap((c, i) => (i > 0 && c.day.slice(0, 7) !== candles[i - 1]!.day.slice(0, 7) ? [i] : []));
  const every = Math.ceil((months.length * 44) / plotW);
  const near = at === null ? undefined : candles[at];
  const mark = marks.find((m) => m.i === at);
  function follow(e: PointerEvent<HTMLDivElement>) {
    const i = Math.floor((e.clientX - e.currentTarget.getBoundingClientRect().left) / step);
    setAt(i >= 0 && i < candles.length ? i : null);
  }
  return (
    <div ref={box} className="relative touch-pan-y" style={{ height: H }} onPointerMove={follow} onPointerDown={follow} onPointerLeave={() => setAt(null)}>
      {past !== null && past.length === 0 && <p className="absolute inset-0 grid place-items-center text-center text-soft">No past prices yet. They need live data, and arrive a few minutes after a start.</p>}
      {width > 0 && candles.length > 0 && past!.length > 0 && (
        <svg width={width} height={H} className="block" role="img" aria-label={`Daily prices from ${say(candles[0]!.day)} to ${say(candles.at(-1)!.day)}: low ${formatPrice(bottom)}, high ${formatPrice(top)}, now ${formatPrice(candles.at(-1)!.close)}. ${marks.length} signals marked.`}>
          {months.filter((_, n) => n % every === 0).map((i) => (
            <g key={i}><line x1={x(i)} x2={x(i)} y1={0} y2={plotH} stroke="var(--color-line)" strokeOpacity={0.45} />
              <text x={x(i)} y={H - 5} textAnchor="middle" className="fill-soft text-sm">{new Date(`${candles[i]!.day}T00:00:00`).toLocaleDateString("en-IN", { month: "short" })}</text></g>
          ))}
          {candles.map((c, i) => {
            const colour = c.close >= c.open ? "var(--color-up)" : "var(--color-down)";
            return (
              <g key={c.day} stroke={colour} fill={colour}>
                <line x1={x(i)} x2={x(i)} y1={y(c.high)} y2={y(c.low)} />
                <rect x={x(i) - body / 2} y={y(Math.max(c.open, c.close))} width={body} height={Math.max(1, Math.abs(y(c.open) - y(c.close)))} stroke="none" />
              </g>
            );
          })}
          {marks.map(({ i, up }) => {
            const tip = up ? y(candles[i]!.low) + 5 : y(candles[i]!.high) - 5;
            return <path key={i} d={`M${x(i)} ${tip}l-4 ${up ? 7 : -7}h8z`} fill="var(--color-straw)" />;
          })}
          <text x={plotW + 8} y={y(candles.at(-1)!.close) + 4} className="fill-ink text-sm font-semibold">{formatPrice(candles.at(-1)!.close)}</text>
          {at !== null && near && <line x1={x(at)} x2={x(at)} y1={0} y2={plotH} stroke="var(--color-soft)" />}
        </svg>
      )}
      {near && (
        <p className="pointer-events-none absolute top-0 left-0 rounded-lg bg-raised px-3 py-1.5 text-sm">
          {say(near.day)}: open {formatPrice(near.open)}, high {formatPrice(near.high)}, low {formatPrice(near.low)}, close <strong className="font-semibold">{formatPrice(near.close)}</strong>
          {mark && <><br />Signal: {ACTIONS[mark.action].name}</>}
        </p>
      )}
    </div>
  );
}
