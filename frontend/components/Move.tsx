import { formatPercent } from "@/lib/format";

/** Flat when the move shows as 0.00%. */
export const direction = (pct: number | null) => (pct === null || Math.abs(pct) < 0.005 ? "flat" : pct > 0 ? "up" : "down");

/** Direction is given by the arrow and the sign as well as by colour. */
export function Move({ pct, className = "" }: { pct: number | null; className?: string }) {
  const way = direction(pct);
  const colour = way === "up" ? "text-up-text" : way === "down" ? "text-down-text" : "text-soft";
  return (
    <span className={`inline-flex items-baseline gap-1 whitespace-nowrap ${colour} ${className}`}>
      {way !== "flat" && (
        <svg viewBox="0 0 8 7" className="h-[0.5em] w-[0.58em] fill-current" aria-hidden>
          <path d={way === "up" ? "M4 0 8 7H0Z" : "M4 7 0 0h8Z"} />
        </svg>
      )}
      {formatPercent(pct)}
    </span>
  );
}
