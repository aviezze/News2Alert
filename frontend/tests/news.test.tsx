import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { NewsList } from "@/components/NewsList";
import { ToneBar } from "@/components/ToneBar";
import { newsNotice, pick, toneWords } from "@/lib/news";
import { initial, reduce } from "@/lib/store";
import type { NewsItem, NewsStatus } from "@/lib/types";

vi.mock("next/link", () => ({ default: (props: Record<string, unknown>) => <a {...(props as object)} /> }));
afterEach(cleanup);

const item = (id: string, extra: Partial<NewsItem> = {}): NewsItem => ({
  id, source: "bs-markets", label: "Business Standard", kind: "news", title: `Story ${id}`, url: "https://example.com/a",
  author: null, published_at: "2026-12-21T08:00:00Z", seen_at: "2026-12-21T08:00:20Z", symbols: ["TCS"], market: false,
  tone: "BULLISH", confidence: 0.91, score: 0.88, model: "finbert", promo: [], reach: 0, also: [], routine: "", readings: {}, simulated: false, ...extra,
});

test("a story that arrives twice is shown once, with its newest score", () => {
  let state = reduce(initial, { type: "news", items: [item("a", { tone: "NEUTRAL" }), item("b")] });
  state = reduce(state, { type: "news", items: [item("a", { tone: "BEARISH" })] });
  expect(Object.keys(state.news)).toHaveLength(2);
  expect(state.news.a!.tone).toBe("BEARISH");
});

test("a page left open all week does not collect stories without end", () => {
  const many = Array.from({ length: 900 }, (_, i) => item(`n${i}`, { published_at: new Date(1e12 + i * 1000).toISOString() }));
  const state = reduce(initial, { type: "news", items: many });
  expect(Object.keys(state.news)).toHaveLength(600);
  expect(state.news.n899).toBeDefined();
  expect(state.news.n0).toBeUndefined();
});

test("picks by company, kind and tone, newest first", () => {
  const news = {
    a: item("a", { published_at: "2026-12-21T08:00:00Z" }),
    b: item("b", { published_at: "2026-12-21T09:00:00Z" }),
    c: item("c", { symbols: ["M&M"], kind: "social", tone: "BEARISH" }),
  };
  expect(pick(news, { symbol: "TCS" }).map((n) => n.id)).toEqual(["b", "a"]);
  expect(pick(news, { kind: "social" }).map((n) => n.id)).toEqual(["c"]);
  expect(pick(news, { tone: "BEARISH" }).map((n) => n.id)).toEqual(["c"]);
});

test("each story shows its tone in words, its source, and a safe link", () => {
  render(<NewsList items={[item("a", { symbols: ["M&M"], also: ["Mint"] })]} empty="Nothing" />);
  const row = screen.getByRole("listitem");
  expect(within(row).getByText("Bullish")).toBeTruthy();
  expect(within(row).getByText(/91% sure/)).toBeTruthy();
  expect(within(row).getByText(/Business Standard/).textContent).toContain("also in Mint");
  const link = within(row).getByRole("link", { name: "Story a" });
  expect(link.getAttribute("rel")).toContain("noopener");
  expect(within(row).getByRole("link", { name: "M&M" }).getAttribute("href")).toBe("/stock/M%26M");
});

test("the word list gives no percentage, because it has none", () => {
  render(<NewsList items={[item("a", { model: "words", confidence: 0.8 })]} empty="" />);
  expect(screen.queryByText(/% sure/)).toBeNull();
  expect(screen.getByText("by word list")).toBeTruthy();
});

test("a story without a usable link is still readable", () => {
  render(<NewsList items={[item("a", { url: null, symbols: [] })]} empty="Nothing" />);
  expect(screen.getByText("Story a").closest("a")).toBeNull();
});

test("promotional wording is named without an accusation", () => {
  render(<NewsList items={[item("a", { kind: "social", promo: ["Promises a sure profit"] })]} empty="Nothing" />);
  const note = screen.getByText(/Promotional wording/).textContent!;
  expect(note).toContain("Promises a sure profit");
  expect(note).not.toMatch(/fraud|scam/i);
});

test("an empty list says why", () => {
  render(<NewsList items={[]} empty="No stories about TCS in the last week." />);
  expect(screen.getByText("No stories about TCS in the last week.")).toBeTruthy();
});

test("long lists open in steps", async () => {
  render(<NewsList items={Array.from({ length: 70 }, (_, i) => item(`n${i}`))} empty="" />);
  expect(screen.getAllByRole("listitem")).toHaveLength(40);
  await userEvent.click(screen.getByRole("button", { name: "Show more" }));
  expect(screen.getAllByRole("listitem")).toHaveLength(70);
});

test("tone in words", () => {
  expect([0.6, 0.2, 0.05, -0.2, -0.7, null].map(toneWords)).toEqual([
    "Mostly bullish", "Leaning bullish", "Mixed", "Leaning bearish", "Mostly bearish", "Too few to tell",
  ]);
});

test("the tone bar gives counts in text, not only in colour", () => {
  render(<ToneBar name="News and filings" tone={{ items: 6, bullish: 3, bearish: 2, neutral: 1, promotional: 0, score: 0.2 }} />);
  expect(screen.getByText("Leaning bullish")).toBeTruthy();
  expect(screen.getByText(/2 bearish, 1 neutral or mixed, 3 bullish/)).toBeTruthy();
});

const status = (extra: Partial<NewsStatus> = {}): NewsStatus => ({
  sources: [{ name: "a", label: "A", state: "up", detail: "", every: 45, checked_at: null, newest_at: null, items_today: 1 }],
  models: [{ name: "finbert", label: "FinBERT", state: "ready", detail: "", progress: null }], accuracy: [], reader: null, ...extra,
});

test("says what is wrong with the news, one thing at a time", () => {
  expect(newsNotice(null)).toMatch(/news service is not running/i);
  expect(newsNotice(status())).toBeNull();
  const down = { ...status().sources[0]!, state: "down" as const };
  expect(newsNotice(status({ sources: [down] }))).toMatch(/no news source is answering/i);
  const loading = { name: "finbert", label: "FinBERT", state: "downloading" as const, detail: "45 of 111 MB", progress: 0.4 };
  expect(newsNotice(status({ models: [loading] }))).toMatch(/45 of 111 MB/);
});

const reading = { event: "results", claim: "report", tone: "BEARISH", impact: 2, reason: "Profit fell short of forecasts.", agreed: true } as const;

test("a story reads for each share as Gemini found it", () => {
  const news = { a: item("a", { symbols: ["INFY", "TCS"], tone: "BULLISH", readings: { INFY: { ...reading, tone: "BULLISH" }, TCS: reading } }) };
  expect(pick(news, { symbol: "TCS" })[0]!.tone).toBe("BEARISH");
  expect(pick(news, { symbol: "TCS" })[0]!.score).toBeLessThan(0);
  expect(pick(news, { symbol: "INFY" })[0]!.tone).toBe("BULLISH");
  expect(Object.keys(pick(news, {})[0]!.readings)).toEqual(["INFY", "TCS"]);
});
test("routine filings and stories about no followed share stay out of sight", () => {
  const news = { a: item("a"), b: item("b", { kind: "filing", routine: "Trading window" }), c: item("c", { symbols: [] }), d: item("d", { symbols: [], market: true }) };
  expect(pick(news, {}).map((n) => n.id).sort()).toEqual(["a", "d"]);
  expect(pick(news, { routine: true }).map((n) => n.id).sort()).toEqual(["a", "b", "d"]);
});
test("a reading shows its reason, how much it matters, and whether it is only a rumour", () => {
  render(<NewsList items={[item("a", { tone: "BEARISH", model: "gemini", readings: { TCS: { ...reading, claim: "rumour" } } })]} empty="" />);
  expect(screen.getByText(/Not confirmed. Profit fell short/)).toBeTruthy();
  expect(screen.getByText("Matters")).toBeTruthy();
});
