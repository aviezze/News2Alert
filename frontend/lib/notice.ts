import { formatTime } from "./format";
import type { Status } from "./types";

const FULL_NAMES: Record<string, string> = { yfinance: "Yahoo Finance" };
export const providerName = (name: string) => FULL_NAMES[name] ?? name;

interface Situation { linked: boolean; status: Status | null; hasPrices: boolean }

/** The one problem worth telling the reader about, or null. */
export function notice({ linked, status, hasPrices }: Situation): string | null {
  if (!status) return linked ? null : "News2Alert is not answering yet. This page keeps trying.";
  if (!linked) return "Connection lost. Reconnecting.";
  if (!status.worker_alive) return "The price service has stopped. Start News2Alert again to get prices.";
  if (status.providers.some((p) => p.state === "up")) return null;

  const trouble = status.providers.find((p) => p.state === "down" || p.state === "rate_limited");
  if (trouble) {
    const problem = trouble.state === "rate_limited" ? "is limiting requests" : "is not answering";
    const next = trouble.retry_at ? ` Next try at ${formatTime(trouble.retry_at)}.` : "";
    return `${providerName(trouble.name)} ${problem}.${next}`;
  }
  return hasPrices ? null : "Getting the first prices. This can take a minute.";
}
