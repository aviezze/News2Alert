import { expect, test } from "vitest";
import { withToday } from "@/lib/candles";
import type { Quote } from "@/lib/types";

const past = [{ day: "2026-12-18", open: 10, high: 12, low: 9, close: 11 }];
const quote = { event_time: "2026-12-21T05:00:00Z", price: 13, open: 11, high: 12.5, low: 10.5 } as Quote;

test("today so far joins the past days, once", () => {
  expect(withToday(past, quote)[1]).toEqual({ day: "2026-12-21", open: 11, high: 13, low: 10.5, close: 13 });
  expect(withToday(past, { ...quote, event_time: "2026-12-18T09:00:00Z" })).toEqual(past);
  expect(withToday([], quote)).toEqual([]);
});
