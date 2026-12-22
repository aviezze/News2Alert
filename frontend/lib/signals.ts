import type { Action, Signal, Signals } from "./types";

export const ACTIONS: Record<Action, { name: string; way: "up" | "down" | "flat" }> = {
  BUY: { name: "Buy", way: "up" }, ACCUMULATE: { name: "Buy a little", way: "up" }, HOLD: { name: "Hold", way: "flat" },
  REDUCE: { name: "Sell a little", way: "down" }, SELL: { name: "Sell", way: "down" }, AVOID: { name: "Avoid", way: "flat" },
};
export const COLOUR = { up: "text-up-text", down: "text-down-text", flat: "text-ink" };
const pct = (share: number) => `${Math.round(share * 100)}%`;

export function signalNotice(signals: Signals): string | null {
  const s = signals.status;
  if (!s) return "Signals are not available. They need live data, and the signal service must be running.";
  if (signals.items.length > 0) return null;
  if (s.learning) return `Studying ten years of prices: ${s.learned} of ${s.followed} shares done. This happens once a day and takes 5 to 15 minutes.`;
  return "Signals are not available, because past prices or today's prices are missing.";
}

export function overall(signals: Signals | null): string | null {
  const s = signals?.status;
  if (!s || !s.tested) return null;
  return `Over the whole test, following the signals earned more than just holding on ${s.beat_holding} of ${s.tested} shares, after costs.`;
}

/** How far to trust a signal, from years the model had not seen. */
export function trust(signal: Signal): string {
  const { odds, action } = signal;
  if (!odds) return action === "HOLD" || action === "AVOID" ? "" : "Too few past cases to say how often this signal is right.";
  const went = ACTIONS[action].way === "up" ? "rose" : "fell";
  return `In past tests the share ${went} within a week ${pct(odds.right)} of the time after this signal. In any week it ${went} ${pct(odds.usual)} of the time.`;
}

export function accuracyText(signals: Signals): string | null {
  const a = signals.status?.accuracy;
  if (!a) return null;
  const better = a.right > a.always_up + 0.01;
  return `Tested on ${a.first_year} to ${a.last_year}, the price model got the direction of the next week right ${(100 * a.right).toFixed(1)}% of the time. Always saying “up” was right ${(100 * a.always_up).toFixed(1)}% of the time${better ? "." : ", so the model adds nothing on its own."} Its average miss was ${a.error.toFixed(2)}%, against ${a.error_no_change.toFixed(2)}% for saying “no change”.`;
}
