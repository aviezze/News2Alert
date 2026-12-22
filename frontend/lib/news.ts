import type { NewsItem, NewsKind, NewsStatus, Tone } from "./types";

export const stockPath = (symbol: string) => `/stock/${encodeURIComponent(symbol)}`;

interface Filter { symbol?: string; market?: boolean; kind?: NewsKind; tone?: Tone; routine?: boolean }
const SIGN: Partial<Record<Tone, number>> = { BULLISH: 1, BEARISH: -1 };

/** The story as it reads for one of its shares. It can be good for one and bad for another. */
function about(item: NewsItem, symbol?: string): NewsItem {
  const reading = symbol ? item.readings[symbol] : undefined;
  return reading ? { ...item, tone: reading.tone, score: (SIGN[reading.tone] ?? 0) * (reading.impact || 0.5), readings: { [symbol!]: reading } } : item;
}

export function pick(news: Record<string, NewsItem>, { symbol, market, kind, tone, routine }: Filter): NewsItem[] {
  return Object.values(news)
    .filter((n) => (n.market || n.symbols.length > 0) && (routine || !n.routine)) // no share left: Gemini found the link was wrong
    .map((n) => about(n, symbol))
    .filter((n) => (!symbol || n.symbols.includes(symbol)) && (!market || n.market) && (!kind || n.kind === kind) && (!tone || n.tone === tone))
    .sort((a, b) => Date.parse(b.published_at) - Date.parse(a.published_at));
}

export function toneWords(score: number | null): string {
  if (score === null) return "Too few to tell";
  if (Math.abs(score) < 0.12) return "Mixed";
  return `${Math.abs(score) >= 0.5 ? "Mostly" : "Leaning"} ${score > 0 ? "bullish" : "bearish"}`;
}

/** The one thing about the news worth telling the reader, or null. */
export function newsNotice(status: NewsStatus | null): string | null {
  if (!status) return "The news service is not running, so nothing new will appear here.";
  const tried = status.sources.filter((s) => s.state === "up" || s.state === "down");
  if (tried.length > 0 && tried.every((s) => s.state === "down")) return "No news source is answering. The Data sources page has the details.";
  const loading = status.models.find((m) => m.state === "downloading" && m.progress !== null);
  if (loading) return `${loading.label} is downloading (${loading.detail}). Until it is ready, a simpler method judges the tone.`;
  const failed = status.models.find((m) => m.state === "failed");
  if (failed) return `${failed.label} could not be loaded, so a simpler method judges the tone. It will try again.`;
  return null;
}
