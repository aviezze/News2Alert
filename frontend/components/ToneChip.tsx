import type { NewsItem, Tone } from "@/lib/types";

export const TONES: Record<Tone, { name: string; text: string; fill: string; chip: string; shape: string }> = {
  BULLISH: { name: "Bullish", text: "text-up-text", fill: "fill-up", chip: "text-up-text", shape: "M4 .5 8 7.5H0Z" },
  BEARISH: { name: "Bearish", text: "text-down-text", fill: "fill-down", chip: "text-down-text", shape: "M4 7.5 0 .5h8Z" },
  NEUTRAL: { name: "Neutral", text: "text-ink", fill: "fill-soft", chip: "text-soft", shape: "M0 2.75h8v2.5H0Z" },
  MIXED: { name: "Mixed", text: "text-ink", fill: "fill-soft", chip: "text-ink", shape: "M4 0 8 4 4 8 0 4Z" },
};

const IMPACT = ["Nothing new", "Small", "Matters", "Major"];

/** The shape and the word carry the meaning; colour only helps. */
export function ToneChip({ tone, confidence, model, impact }: Pick<NewsItem, "tone" | "confidence" | "model"> & { impact?: number }) {
  const { name, chip, shape } = TONES[tone];
  return (
    <span className="inline-flex items-baseline gap-2 whitespace-nowrap">
      <span className={`inline-flex items-center gap-1.5 ${chip}`}>
        <svg viewBox="0 0 8 8" className="size-2 fill-current" aria-hidden><path d={shape} /></svg>
        {name}
      </span>
      <span className="text-sm text-soft">{impact !== undefined ? IMPACT[impact] : model === "gemini" ? "by Gemini" : model === "words" ? "by word list" : `${Math.round(confidence * 100)}% sure`}</span>
    </span>
  );
}
