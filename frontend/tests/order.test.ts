import { sortBoard } from "@/lib/order";
import type { Instrument, Quote } from "@/lib/types";

const item = (symbol: string, sector: string): Instrument => ({ symbol, name: symbol, sector, kind: "equity", groups: [], priced: true });
const items = [item("B", "Power"), item("A", "FMCG"), item("C", "FMCG"), item("D", "Power")];
const q = (change_pct: number) => ({ change_pct }) as Quote;
const quotes = { A: q(-2), B: q(3), C: q(1) }; // D has no price
const symbols = (order: Parameters<typeof sortBoard>[2]) => sortBoard(items, quotes, order).map((i) => i.symbol).join("");

test("orders", () => {
  expect(symbols("name")).toBe("ABCD");
  expect(symbols("gains")).toBe("BCAD");
  expect(symbols("falls")).toBe("ACBD");
  expect(symbols("sector")).toBe("ACBD");
});
