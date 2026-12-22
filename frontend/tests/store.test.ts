import { initial, reduce, type State } from "@/lib/store";
import type { Quote, Status } from "@/lib/types";

const at = (hhmm: string, day = 21) => `2026-12-${day}T${hhmm}:00+05:30`;
const ms = (iso: string) => Date.parse(iso);

function quote(price: number, time: string, symbol = "TCS"): Quote {
  return {
    symbol, price, prev_close: 100, open: 100, high: 110, low: 90, volume: 5, change: price - 100,
    change_pct: price - 100, event_time: time, received_time: time, source: "t", quality: "DELAYED",
  };
}
const status = (unavailable: Status["unavailable"] = {}) => ({ worker_alive: true, unavailable }) as Status;
const start = (...quotes: Quote[]): State => reduce(initial, { type: "snapshot", quotes, status: status() });

test("a snapshot replaces what was on screen", () => {
  const s = reduce(start(quote(101, at("11:00"), "INFY")), { type: "snapshot", quotes: [quote(102, at("11:00"))], status: status() });
  expect(Object.keys(s.quotes)).toEqual(["TCS"]);
});

test("a live price updates the tile and extends its line", () => {
  let s = reduce(start(quote(101, at("11:00"))), { type: "lines", lines: { TCS: [[ms(at("10:58")), 100.5], [ms(at("10:59")), 101]] } });
  expect(s.lines.TCS).toEqual([[ms(at("10:59")), 100.5], [ms(at("11:00")), 101]]);
  s = reduce(s, { type: "quotes", quotes: [quote(103, at("11:01"))] });
  expect(s.quotes.TCS!.price).toBe(103);
  expect(s.lines.TCS!.at(-1)).toEqual([ms(at("11:01")), 103]);
});

test("several prices inside one minute move the end of the line, not add points", () => {
  let s = start(quote(101, at("11:00")));
  s = reduce(s, { type: "quotes", quotes: [quote(102, "2026-12-21T11:00:10+05:30")] });
  s = reduce(s, { type: "quotes", quotes: [quote(103, "2026-12-21T11:00:40+05:30")] });
  expect(s.lines.TCS!.length).toBe(1);
  expect(s.lines.TCS![0]![1]).toBe(103);
});

test("the line starts again when the replay loops or a new day begins", () => {
  let s = reduce(start(quote(101, at("15:30"))), { type: "quotes", quotes: [quote(99, at("09:16"))] });
  expect(s.lines.TCS).toEqual([[ms(at("09:16")), 99]]);
  s = reduce(s, { type: "quotes", quotes: [quote(98, at("09:16", 22))] });
  expect(s.lines.TCS).toEqual([[ms(at("09:16", 22)), 98]]);
});

test("a withdrawn price disappears and says when it was last known", () => {
  const s = reduce(start(quote(101, at("11:00"))), { type: "status", status: status({ TCS: at("11:00") }) });
  expect(s.quotes.TCS).toBeUndefined();
  expect(s.status!.unavailable.TCS).toBe(at("11:00"));
});

test("a price that comes back is shown at once", () => {
  let s = reduce(start(), { type: "status", status: status({ TCS: at("11:00") }) });
  s = reduce(s, { type: "quotes", quotes: [quote(105, at("11:40"))] });
  expect(s.quotes.TCS!.price).toBe(105);
  expect(s.status!.unavailable).not.toHaveProperty("TCS");
});

test("history that arrives late does not erase newer points", () => {
  let s = start(quote(103, at("11:02")));
  s = reduce(s, { type: "lines", lines: { TCS: [[ms(at("10:59")), 101]] } });
  expect(s.lines.TCS).toEqual([[ms(at("11:00")), 101], [ms(at("11:02")), 103]]);
});

test("unchanged stocks keep the same objects, so their tiles are not drawn again", () => {
  const s = start(quote(101, at("11:00")), quote(50, at("11:00"), "INFY"));
  const next = reduce(s, { type: "quotes", quotes: [quote(102, at("11:01"))] });
  expect(next.quotes.INFY).toBe(s.quotes.INFY);
  expect(next.lines.INFY).toBe(s.lines.INFY);
});

test("losing the connection for long withdraws every price and keeps its last time", () => {
  const s = reduce(start(quote(101, at("11:00"))), { type: "withdraw" });
  expect(s.quotes).toEqual({});
  expect(s.status!.unavailable.TCS).toBe(at("11:00"));
});
