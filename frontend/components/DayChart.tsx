"use client";

import { type PointerEvent, useEffect, useId, useRef, useState } from "react";
import { formatPrice, formatTime } from "@/lib/format";
import type { NewsItem, Point } from "@/lib/types";
import { TONES } from "./ToneChip";

const AXIS = 22; // hour labels
const NEWS = 22; // the row of story marks
const RIGHT = 76; // price labels
const HOUR = 3_600_000;

interface Props { points: Point[]; prevClose: number | null; from: number; to: number; way: "up" | "down" | "flat"; news?: NewsItem[]; height?: number }

const NO_NEWS: NewsItem[] = [];

/** The day's price, with every story marked at the minute it came out. */
export function DayChart({ points, prevClose, from, to, way, news = NO_NEWS, height: HEIGHT = 320 }: Props) {
  const fade = useId();
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [time, setTime] = useState<number | null>(null);
  useEffect(() => {
    const watch = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    if (box.current) watch.observe(box.current);
    return () => watch.disconnect();
  }, []);

  const inDay = points.filter(([t]) => t >= from && t <= to + 60_000);
  const plotW = Math.max(1, width - RIGHT);
  const plotH = HEIGHT - AXIS - (news === NO_NEWS ? 0 : NEWS);
  const colour = way === "up" ? "var(--color-up)" : way === "down" ? "var(--color-down)" : "var(--color-soft)";
  const values = inDay.map(([, v]) => v).concat(prevClose ?? []);
  const top = Math.max(...values);
  const bottom = Math.min(...values);
  const span = top - bottom || top * 0.001 || 1;
  const x = (t: number) => Math.min(1, Math.max(0, (t - from) / (to - from))) * plotW;
  const y = (v: number) => 8 + ((top - v) / span) * (plotH - 16);
  const path = inDay.map(([t, v], i) => `${i ? "L" : "M"}${x(t).toFixed(1)} ${y(v).toFixed(1)}`).join("");
  const stories = news.filter((n) => Date.parse(n.published_at) >= from && Date.parse(n.published_at) <= to);

  const every = plotW < 420 ? 2 * HOUR : HOUR;
  const hours: number[] = [];
  for (let t = Math.ceil((from - HOUR / 2) / HOUR) * HOUR + HOUR / 2; t <= to; t += every) if (t >= from) hours.push(t); // IST hours fall on the UTC half hour

  function follow(event: PointerEvent<HTMLDivElement>) {
    const left = event.currentTarget.getBoundingClientRect().left;
    setTime(from + Math.min(1, Math.max(0, (event.clientX - left) / plotW)) * (to - from));
  }
  const near = time === null || inDay.length === 0 ? null
    : inDay.reduce((best, p) => (Math.abs(p[0] - time) < Math.abs(best[0] - time) ? p : best));
  const reach = ((to - from) / plotW) * 10; // ten pixels
  const story = time === null ? undefined
    : stories.reduce<NewsItem | undefined>((best, n) => {
        const gap = Math.abs(Date.parse(n.published_at) - time);
        return gap <= reach && (!best || gap < Math.abs(Date.parse(best.published_at) - time)) ? n : best;
      }, undefined);

  return (
    <div ref={box} className="relative touch-pan-y" style={{ height: HEIGHT }} onPointerMove={follow} onPointerDown={follow} onPointerLeave={() => setTime(null)}>
      {inDay.length === 0 && <p className="absolute inset-0 grid place-items-center text-soft">No prices for this day yet</p>}
      {width > 0 && inDay.length > 0 && (
        <svg width={width} height={HEIGHT} className="block" role="img"
          aria-label={`Price from ${formatTime(inDay[0]![0])} to ${formatTime(inDay.at(-1)![0])}: low ${formatPrice(Math.min(...inDay.map((p) => p[1])))}, high ${formatPrice(Math.max(...inDay.map((p) => p[1])))}, now ${formatPrice(inDay.at(-1)![1])}. ${stories.length} stories marked.`}>
          {hours.map((t) => (
            <g key={t}>
              <line x1={x(t)} x2={x(t)} y1={0} y2={plotH} stroke="var(--color-line)" strokeOpacity={0.45} />
              <text x={x(t)} y={HEIGHT - 5} textAnchor="middle" className="fill-soft text-sm">{formatTime(t)}</text>
            </g>
          ))}
          {prevClose !== null && (
            <>
              <line x1={0} x2={plotW} y1={y(prevClose)} y2={y(prevClose)} stroke="var(--color-soft)" strokeOpacity={0.6} />
              <text x={plotW + 8} y={y(prevClose) + 4} className="fill-soft text-sm">{formatPrice(prevClose)}</text>
            </>
          )}
          <defs>
            <linearGradient id={fade} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" stopColor={colour} stopOpacity={0.22} /><stop offset="1" stopColor={colour} stopOpacity={0} />
            </linearGradient>
          </defs>
          <path d={`${path}L${x(inDay.at(-1)![0]).toFixed(1)} ${plotH}L${x(inDay[0]![0]).toFixed(1)} ${plotH}Z`} fill={`url(#${fade})`} />
          <path d={path} fill="none" stroke={colour} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          <circle cx={x(inDay.at(-1)![0])} cy={y(inDay.at(-1)![1])} r={4} fill={colour} stroke="var(--color-ground)" strokeWidth={2} />
          {(prevClose === null || Math.abs(y(inDay.at(-1)![1]) - y(prevClose)) > 14) && (
            <text x={plotW + 8} y={y(inDay.at(-1)![1]) + 4} className="fill-ink text-sm font-semibold">{formatPrice(inDay.at(-1)![1])}</text>
          )}
          {stories.length > 0 && <text x={plotW + 8} y={plotH + 16} className="fill-soft text-sm">News</text>}
          {stories.map((n) => {
            const at = x(Date.parse(n.published_at));
            return (
              <g key={n.id}>
                {n === story && <line x1={at} x2={at} y1={0} y2={plotH} stroke="var(--color-ink)" />}
                <svg x={at - 5} y={plotH + 7} width={10} height={10} viewBox="0 0 8 8" className={TONES[n.tone].fill} stroke="var(--color-ground)" strokeWidth={0.8} overflow="visible">
                  <path d={TONES[n.tone].shape} />
                </svg>
              </g>
            );
          })}
          {near && !story && (
            <>
              <line x1={x(near[0])} x2={x(near[0])} y1={0} y2={plotH} stroke="var(--color-soft)" />
              <circle cx={x(near[0])} cy={y(near[1])} r={4} fill="var(--color-ink)" />
            </>
          )}
        </svg>
      )}
      {(story || near) && (
        <p className="pointer-events-none absolute top-0 left-0 max-w-[min(100%,46ch)] rounded-lg bg-raised px-3 py-1.5">
          {story
            ? <>{formatTime(story.published_at)} <span className="font-semibold">{TONES[story.tone].name}</span> {story.title}</>
            : <>{formatTime(near![0])} <strong className="font-semibold">{formatPrice(near![1])}</strong></>}
        </p>
      )}
    </div>
  );
}
