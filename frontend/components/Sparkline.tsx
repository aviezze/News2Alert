"use client";

import { type PointerEvent, useState } from "react";
import { formatPrice, formatTime } from "@/lib/format";
import type { Point } from "@/lib/types";

const W = 200;
const H = 48;
const PAD = 3;

interface Props {
  points: Point[];
  prevClose: number | null;
  from: number; // the session's start and end, so every line shares one time axis
  to: number;
  way: "up" | "down" | "flat";
}

export function Sparkline({ points, prevClose, from, to, way }: Props) {
  const [at, setAt] = useState<number | null>(null);
  const inDay = points.filter(([t]) => t >= from && t <= to + 60_000);
  if (inDay.length === 0) return <div style={{ aspectRatio: `${W}/${H}` }} />;

  const values = inDay.map(([, v]) => v).concat(prevClose ?? []);
  const low = Math.min(...values);
  const span = Math.max(...values) - low || 1;
  const x = (t: number) => (Math.min(1, (t - from) / (to - from))) * W;
  const y = (v: number) => PAD + (1 - (v - low) / span) * (H - 2 * PAD);
  const path = inDay.map(([t, v], i) => `${i ? "L" : "M"}${x(t).toFixed(1)} ${y(v).toFixed(1)}`).join("");

  const colour = way === "up" ? "var(--color-up)" : way === "down" ? "var(--color-down)" : "var(--color-soft)";

  function follow(event: PointerEvent<HTMLDivElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const time = from + ((event.clientX - box.left) / box.width) * (to - from);
    let nearest = 0;
    inDay.forEach(([t], i) => { if (Math.abs(t - time) < Math.abs(inDay[nearest]![0] - time)) nearest = i; });
    setAt(nearest);
  }

  const marked = at === null ? null : (inDay[Math.min(at, inDay.length - 1)] ?? null);
  const end = marked ?? inDay.at(-1)!;
  return (
    <div className="relative touch-pan-y" onPointerMove={follow} onPointerDown={follow} onPointerLeave={() => setAt(null)}>
      <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="block w-full overflow-visible" style={{ aspectRatio: `${W}/${H}` }} aria-hidden>
        {prevClose !== null && (
          <line x1={0} x2={W} y1={y(prevClose)} y2={y(prevClose)} stroke="var(--color-line)" strokeWidth={1} vectorEffect="non-scaling-stroke" />
        )}
        {marked && <line x1={x(marked[0])} x2={x(marked[0])} y1={0} y2={H} stroke="var(--color-soft)" strokeWidth={1} vectorEffect="non-scaling-stroke" />}
        <path d={path} fill="none" stroke={colour} strokeWidth={1.75} strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
      </svg>
      <span className="absolute size-1.5 -translate-1/2 rounded-full" style={{ left: `${(x(end[0]) / W) * 100}%`, top: `${(y(end[1]) / H) * 100}%`, background: colour}} />
      {marked && (
        <span className="pointer-events-none absolute -top-1 right-0 -translate-y-full rounded bg-raised text-ink px-1.5 py-0.5 text-sm whitespace-nowrap">
          {formatTime(marked[0])} <strong className="font-semibold">{formatPrice(marked[1])}</strong>
        </span>
      )}
    </div>
  );
}
