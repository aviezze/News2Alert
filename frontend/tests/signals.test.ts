import { afterEach, expect, test, vi } from "vitest";
import { notify } from "@/lib/notify";
import { accuracyText, overall, signalNotice, trust } from "@/lib/signals";
import type { Signal, Signals } from "@/lib/types";

const signal: Signal = { symbol: "TCS", action: "BUY", score: 45, price: 100, stop: 96, target: 106, odds: { right: 0.523, cases: 2134, usual: 0.531 }, reasons: [] };
const status = { followed: 50, learned: 12, learning: true, checked_at: null, tested: 33, beat_holding: 6, accuracy: { first_year: 2019, last_year: 2026, forecasts: 63113, right: 0.5216, always_up: 0.5311, error: 2.98, error_no_change: 2.97 } };
const signals: Signals = { status, profile: "moderate", items: [] };

test("a signal is shown beside what happens in any week", () => {
  expect(trust(signal)).toMatch(/rose within a week 52% .* any week it rose 53%/);
  expect(trust({ ...signal, action: "SELL", odds: null })).toMatch(/Too few/);
  expect(trust({ ...signal, action: "HOLD", odds: null })).toBe("");
});
test("the model's weakness is said plainly", () => {
  expect(accuracyText(signals)).toMatch(/52\.2%.*53\.1%.*adds nothing/);
});
test("says how often the signals beat holding", () => expect(overall(signals)).toMatch(/6 of 33/));
test("says why there are no signals", () => {
  expect(signalNotice(signals)).toMatch(/12 of 50/);
  expect(signalNotice({ ...signals, status: null })).toMatch(/live data/);
  expect(signalNotice({ ...signals, items: [signal] })).toBeNull();
});

afterEach(() => vi.unstubAllGlobals());
test("a desktop notification comes only when allowed and the reader is elsewhere", () => {
  const made = vi.fn();
  class Fake { static permission = "granted"; onclick = null; constructor(title: string) { made(title); } }
  vi.stubGlobal("Notification", Fake);
  vi.spyOn(document, "hasFocus").mockReturnValue(true);
  notify("a", "TCS fell 6%", "");
  expect(made).not.toHaveBeenCalled();
  vi.spyOn(document, "hasFocus").mockReturnValue(false);
  notify("a", "TCS fell 6%", "");
  expect(made).toHaveBeenCalledWith("TCS fell 6%");
});
