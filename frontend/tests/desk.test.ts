import { expect, test } from "vitest";
import { inWords, withNotes } from "@/lib/desk";
import { overview } from "@/lib/overview";
import { initial, reduce } from "@/lib/store";
import type { Instrument, Quote, Rule } from "@/lib/types";

const rule: Rule = { id: "r", symbol: "TCS", kind: "price_above", value: 123456, created_at: "", fired_at: null, said: null };
const note = { id: "r", symbol: "TCS", text: "TCS is at ₹1,23,457.00.", at: "2026-12-22T05:00:00Z" };

test("alerts are said in words, with Indian numbers", () => {
  expect(inWords(rule)).toBe("Price goes above ₹1,23,456");
  expect(inWords({ ...rule, kind: "news_bad", value: null })).toBe("News turns bad");
});
test("an alert that rings pops up, can be closed, and is marked as done", () => {
  const rung = reduce(initial, { type: "shocks", items: [], alert: false, notes: [note] });
  expect(rung.notes).toEqual([note]);
  expect(reduce(rung, { type: "dismiss", id: "r" }).notes).toEqual([]);
  const desk = { watchlist: [], rules: [rule], phone: { shocks_from: "MEDIUM" as const, only_watchlist: false, brief: true }, chat: null, bot: null, bot_problem: "", email: false };
  expect(withNotes(desk, [note])!.rules[0]!.fired_at).toBe(note.at);
});
test("the day at a glance counts only known prices", () => {
  const share = (symbol: string, sector: string): Instrument => ({ symbol, name: symbol, sector, kind: "equity", groups: [], priced: true });
  const quotes = { A: { change_pct: 2 }, B: { change_pct: -1 }, C: { change_pct: 0 } } as unknown as Record<string, Quote>;
  const o = overview([share("A", "IT"), share("B", "IT"), share("C", "Oil"), share("D", "Oil")], quotes)!;
  expect([o.rising, o.counted, o.mood]).toEqual([1, 3, "Leaning down"]);
  expect(o.gainers.map((m) => m.symbol)).toEqual(["A"]);
  expect(o.losers.map((m) => m.symbol)).toEqual(["B"]);
  expect(o.sectors[0]).toEqual({ name: "IT", pct: 0.5, count: 2 });
  expect(overview([share("D", "Oil")], quotes)).toBeNull();
});
