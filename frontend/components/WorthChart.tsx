"use client";

import { type PointerEvent, useState } from "react";
import type { Backtest } from "@/lib/types";

const W = 900, H = 280;
const rupees = (v: number) => `₹${Math.round(v).toLocaleString("en-IN")}`;

/** The worth of ₹1,00,000 over time: following the signals, and simply holding. */
export function WorthChart({ result }: { result: Backtest }) {
  const [at, setAt] = useState<number | null>(null);
  const { days, strategy, hold } = result;
  const all = [...strategy, ...hold];
  const top = Math.max(...all), bottom = Math.min(...all);
  const x = (i: number) => (i / Math.max(1, days.length - 1)) * W;
  const y = (v: number) => 8 + ((top - v) / (top - bottom || 1)) * (H - 16);
  const path = (line: number[]) => line.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join("");
  const i = at ?? days.length - 1;
  function follow(e: PointerEvent<SVGSVGElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    setAt(Math.round(Math.min(1, Math.max(0, (e.clientX - box.left) / box.width)) * (days.length - 1)));
  }
  return (
    <figure>
      <figcaption className="flex flex-wrap gap-x-6 gap-y-1">
        <span className="text-soft">{new Date(`${days[i]}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</span>
        <span><span aria-hidden className="mr-2 inline-block h-0.5 w-4 bg-straw align-middle" />Signals {rupees(strategy[i]!)}</span>
        <span><span aria-hidden className="mr-2 inline-block h-0.5 w-4 bg-soft align-middle" />Just holding {rupees(hold[i]!)}</span>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="mt-3 block h-64 w-full touch-pan-y" role="img" onPointerMove={follow} onPointerLeave={() => setAt(null)}
        aria-label={`₹1,00,000 became ${rupees(strategy.at(-1)!)} with the signals and ${rupees(hold.at(-1)!)} by holding.`}>
        <line x1={0} x2={W} y1={y(100_000)} y2={y(100_000)} stroke="var(--color-line)" vectorEffect="non-scaling-stroke" />
        <path d={path(hold)} fill="none" stroke="var(--color-soft)" strokeWidth={2} vectorEffect="non-scaling-stroke" />
        <path d={path(strategy)} fill="none" stroke="var(--color-straw)" strokeWidth={2} vectorEffect="non-scaling-stroke" />
        {at !== null && <line x1={x(i)} x2={x(i)} y1={0} y2={H} stroke="var(--color-soft)" vectorEffect="non-scaling-stroke" />}
      </svg>
    </figure>
  );
}
