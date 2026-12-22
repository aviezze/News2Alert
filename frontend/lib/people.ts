import type { Desk, Severity, Story } from "./types";
import { SEVERITIES } from "./alerts";

/** Who is reading, as the server tells it. */
export interface Me {
  needed: boolean; first: boolean; ready: boolean; email: string | null; owner: boolean; as_others: boolean; confirmed: boolean; has_password: boolean; google: boolean; mail: boolean;
}
export const NOBODY: Me = { needed: false, first: false, ready: true, email: null, owner: true, as_others: false, confirmed: true, has_password: false, google: false, mail: false };

/** Whether a news alert is one the reader asked to be told about. */
export function wants(desk: Desk | null, story: Story): boolean {
  if (!desk) return false;
  const least = desk.phone.shocks_from;
  if (least === "OFF" || SEVERITIES[story.severity].level < SEVERITIES[least].level) return false;
  return !desk.phone.only_watchlist || desk.watchlist.includes(story.symbol);
}

export const LEVELS: [Severity | "OFF", string][] = [["LOW", "All of them"], ["MEDIUM", "Medium or more"], ["HIGH", "High or more"], ["CRITICAL", "Critical only"], ["OFF", "None"]];

export const DIRECTION = { 1: "Reads good", "-1": "Reads bad", 0: "Could go either way" } as const;

/** TradingView's free charts show the Bombay exchange, which writes M&M as M_M. */
export const chartSymbol = (symbol: string) => `BSE:${symbol.replace(/[^A-Z0-9]/g, "_")}`;
/** BSE Ltd runs the Bombay exchange, so its own shares trade only on the NSE, and those charts leave it out. */
export const onlyOnNse = (symbol: string) => symbol === "BSE";
