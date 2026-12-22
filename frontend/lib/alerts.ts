import type { RadarStatus, Severity, Shock } from "./types";

export const SEVERITIES: Record<Severity, { name: string; level: number }> = {
  LOW: { name: "Low", level: 1 }, MEDIUM: { name: "Medium", level: 2 }, HIGH: { name: "High", level: 3 }, CRITICAL: { name: "Critical", level: 4 },
};

export function headline(shock: Shock, name: string): string {
  if (Math.abs(shock.move) < 0.5) return `${name} is in the news`;
  return `${name} ${shock.move > 0 ? "rose" : "fell"} ${Math.abs(shock.move).toFixed(1)}%`;
}

const indianDay = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" });

/** Events that began on that day, the most serious first. */
export function onDay(shocks: Record<string, Shock>, day: string | undefined): Shock[] {
  return Object.values(shocks)
    .filter((s) => indianDay.format(new Date(s.started_at)) === day)
    .sort((a, b) => b.score - a.score || Date.parse(b.started_at) - Date.parse(a.started_at));
}

export function radarNotice(radar: RadarStatus | null): string | null {
  if (!radar) return "The alert service is not running, so sudden moves are not being watched.";
  if (radar.learned >= radar.followed) return null;
  if (radar.learning) return `Learning what is usual for each share: ${radar.learned} of ${radar.followed} done. Only those are watched so far.`;
  return `${radar.followed - radar.learned} of ${radar.followed} shares are not watched, because their past prices are missing.`;
}
