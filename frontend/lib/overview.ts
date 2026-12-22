import type { Instrument, Quote } from "./types";

export interface Mover { symbol: string; name: string; pct: number }
export interface Overview { rising: number; counted: number; mood: string; gainers: Mover[]; losers: Mover[]; sectors: { name: string; pct: number; count: number }[] }

/** The day at a glance, from the shares whose price is known. */
export function overview(instruments: Instrument[], quotes: Record<string, Quote>, most = 5): Overview | null {
  const moves = instruments.filter((i) => i.kind === "equity").flatMap((i) => {
    const pct = quotes[i.symbol]?.change_pct;
    return pct == null ? [] : [{ symbol: i.symbol, name: i.name, sector: i.sector, pct }];
  }).sort((a, b) => b.pct - a.pct);
  if (moves.length === 0) return null;
  const rising = moves.filter((m) => m.pct > 0).length;
  const share = rising / moves.length;
  const sectors = new Map<string, number[]>();
  for (const m of moves) sectors.set(m.sector, [...(sectors.get(m.sector) ?? []), m.pct]);
  return {
    rising, counted: moves.length,
    mood: share >= 0.7 ? "Mostly rising" : share >= 0.55 ? "Leaning up" : share > 0.45 ? "Mixed" : share > 0.3 ? "Leaning down" : "Mostly falling",
    gainers: moves.filter((m) => m.pct > 0).slice(0, most),
    losers: moves.filter((m) => m.pct < 0).slice(-most).reverse(),
    sectors: [...sectors].map(([name, all]) => ({ name, count: all.length, pct: all.reduce((a, b) => a + b, 0) / all.length })).sort((a, b) => b.pct - a.pct),
  };
}
