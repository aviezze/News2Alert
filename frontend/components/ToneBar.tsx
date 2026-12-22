import { toneWords } from "@/lib/news";
import type { ToneSummary } from "@/lib/types";

/** How the recent items split. Counts are written out, so nothing depends on seeing the colours. */
export function ToneBar({ name, tone }: { name: string; tone: ToneSummary }) {
  const parts = [["bearish", tone.bearish, "bg-down"], ["neutral or mixed", tone.neutral, "bg-line"], ["bullish", tone.bullish, "bg-up"]] as const;
  return (
    <div>
      <p className="flex flex-wrap items-baseline justify-between gap-x-4">
        <span>{name}</span>
        <strong className="font-semibold">{toneWords(tone.score)}</strong>
      </p>
      {tone.items > 0 && (
        <div className="mt-2 flex h-1.5 gap-1" aria-hidden>
          {parts.map(([key, count, colour]) => count > 0 && <div key={key} className={`rounded-full ${colour}`} style={{ flexGrow: count }} />)}
        </div>
      )}
      <p className="mt-1 text-sm text-soft">
        {tone.items > 0 ? parts.map(([key, count]) => `${count} ${key}`).join(", ") : "Nothing in the last two days"}
        {tone.promotional > 0 && `. ${tone.promotional} with promotional wording left out`}
      </p>
    </div>
  );
}
