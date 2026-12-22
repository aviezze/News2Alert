import type { Quote } from "./types";

export interface Candle { day: string; open: number; high: number; low: number; close: number }

const indianDay = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" });

/** Past days, and today so far from the live price. */
export function withToday(past: Candle[], quote: Quote | undefined): Candle[] {
  if (!quote || past.length === 0) return past;
  const day = indianDay.format(new Date(quote.event_time));
  if (day <= past.at(-1)!.day) return past;
  const { price } = quote;
  return [...past, { day, open: quote.open ?? price, high: Math.max(quote.high ?? price, price), low: Math.min(quote.low ?? price, price), close: price }];
}
