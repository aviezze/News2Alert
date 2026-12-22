import { useMemo } from "react";
import { useMarket } from "./MarketProvider";

/** Start and end of continuous trading on the day being shown. */
export function useTradingDay(): { from: number; to: number } | null {
  const open = useMarket().status?.day.phases.find((p) => p.session === "OPEN");
  const start = open?.start;
  const end = open?.end;
  return useMemo(() => (start && end ? { from: Date.parse(start), to: Date.parse(end) } : null), [start, end]);
}
