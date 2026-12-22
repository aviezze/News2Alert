import type { Instrument, Quote } from "./types";

export const ORDERS = { name: "Name", gains: "Biggest gains", falls: "Biggest falls", sector: "Sector" } as const;
export type Order = keyof typeof ORDERS;

/** Stocks without a price always go last when sorting by move. */
export function sortBoard(items: Instrument[], quotes: Record<string, Quote>, order: Order): Instrument[] {
  const byName = (a: Instrument, b: Instrument) => a.name.localeCompare(b.name, "en", { sensitivity: "base" });
  if (order === "name") return items.toSorted(byName);
  if (order === "sector") return items.toSorted((a, b) => a.sector.localeCompare(b.sector, "en") || byName(a, b));
  const sign = order === "gains" ? -1 : 1;
  const rank = (i: Instrument) => {
    const pct = quotes[i.symbol]?.change_pct;
    return pct == null ? Infinity : sign * pct;
  };
  return items.toSorted((a, b) => {
    const x = rank(a), y = rank(b);
    return x === y ? byName(a, b) : x - y;
  });
}
