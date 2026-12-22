import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { ActivityNote } from "@/components/ActivityNote";
import { ShockList } from "@/components/ShockList";
import { headline, onDay, radarNotice } from "@/lib/alerts";
import { initial, reduce } from "@/lib/store";
import type { RadarStatus, Shock } from "@/lib/types";

vi.mock("next/link", () => ({ default: (props: Record<string, unknown>) => <a {...(props as object)} /> }));
afterEach(cleanup);

const shock = (id: string, extra: Partial<Shock> = {}): Shock => ({
  id, symbol: "HCLTECH", severity: "HIGH", direction: -1, score: 66, move: -8.3, started_at: "2026-12-21T05:00:00Z",
  peak_at: "2026-12-21T05:05:00Z", ended_at: null, reasons: ["Down 8.3% today, while the Nifty is +0.3%.", "Trading is 16 times as heavy as usual."],
  causes: [{ title: "HCLTech slumps after revenue miss", url: "https://example.com/a", label: "Paper", published_at: "2026-12-21T04:50:00Z" }],
  simulated: false, ...extra,
});
const names = { HCLTECH: "HCL Technologies" };

test("a new event rings once; an update to it does not", () => {
  let state = reduce(initial, { type: "shocks", items: [shock("a")], alert: true });
  expect(state.ringing.map((s) => s.id)).toEqual(["a"]);
  state = reduce(state, { type: "shocks", items: [shock("a", { score: 70 })], alert: false });
  expect(state.ringing).toHaveLength(1);
  expect(state.shocks.a!.score).toBe(70);
  state = reduce(state, { type: "dismiss", id: "a" });
  expect(state.ringing).toHaveLength(0);
  expect(state.shocks.a).toBeDefined();
});

test("a wave of alerts keeps only the newest pop-ups", () => {
  const state = reduce(initial, { type: "shocks", items: Array.from({ length: 9 }, (_, i) => shock(`s${i}`)), alert: true });
  expect(state.ringing).toHaveLength(3);
  expect(Object.keys(state.shocks)).toHaveLength(9);
});

test("headlines in words", () => {
  expect(headline(shock("a"), "HCL Technologies")).toBe("HCL Technologies fell 8.3%");
  expect(headline(shock("a", { direction: 1, move: 6 }), "Eternal")).toBe("Eternal rose 6.0%");
  expect(headline(shock("a", { direction: -1, move: 0.2 }), "Cipla")).toBe("Cipla is in the news");
});

test("each event shows why, how serious, and what was in the news", () => {
  render(<ShockList shocks={[shock("a")]} names={names} empty="None" />);
  const row = screen.getAllByRole("listitem")[0]!;
  expect(within(row).getByRole("link", { name: "HCL Technologies fell 8.3%" }).getAttribute("href")).toBe("/stock/HCLTECH");
  expect(within(row).getByText("High")).toBeTruthy();
  expect(within(row).getByText(/16 times/)).toBeTruthy();
  expect(within(row).getByRole("link", { name: "HCLTech slumps after revenue miss" }).getAttribute("rel")).toContain("noopener");
});

test("a quiet day says so", () => {
  render(<ShockList shocks={[]} names={names} empty="No sudden moves today." />);
  expect(screen.getByText("No sudden moves today.")).toBeTruthy();
});

test("only the day on screen counts as today, in Indian time", () => {
  const list = [shock("a"), shock("late", { started_at: "2026-12-20T18:35:00Z" }), shock("old", { started_at: "2026-12-20T18:20:00Z" })];
  expect(onDay(Object.fromEntries(list.map((s) => [s.id, s])), "2026-12-21").map((s) => s.id)).toEqual(["a", "late"]);
});

test("unusual activity is described, never judged", () => {
  render(<ActivityNote activity={{ symbol: "X", score: 62, reasons: ["8 accounts posted nearly the same text."], posts: 12 }} />);
  expect(screen.getByText(/62 of 100/)).toBeTruthy();
  expect(document.body.textContent).not.toMatch(/fraud|scam|manipulat/i);
  cleanup();
  render(<ActivityNote activity={{ symbol: "X", score: 0, reasons: [], posts: 0 }} />);
  expect(screen.getByText("Nothing unusual")).toBeTruthy();
});

const status = (extra: Partial<RadarStatus> = {}): RadarStatus => ({
  followed: 51, learned: 51, learning: false, past_days: 38, past_alerts_per_day: 2.1, pattern_ready: true, activity: [], checked_at: "2026-12-21T05:00:00Z", ...extra,
});
test("says when alerts cannot be trusted yet", () => {
  expect(radarNotice(null)).toMatch(/not running/);
  expect(radarNotice(status({ learned: 12, learning: true }))).toMatch(/12 of 51/);
  expect(radarNotice(status({ learned: 49 }))).toMatch(/2 of 51 shares are not watched/);
  expect(radarNotice(status())).toBeNull();
});
