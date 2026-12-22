const MINUS = "\u2212";
const money = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const whole = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
const short = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
const inIndia = (options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-GB", { timeZone: "Asia/Kolkata", ...options });
const clock = inIndia({ hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const clockSeconds = inIndia({ hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" });
const day = inIndia({ weekday: "short", day: "numeric", month: "short" });

export const NOTHING = "n/a";

export const formatPrice = (value: number) => money.format(value);

function signed(value: number, suffix = ""): string {
  const digits = money.format(Math.abs(value));
  if (digits === "0.00") return digits + suffix;
  return (value < 0 ? MINUS : "+") + digits + suffix;
}
export const formatChange = (value: number | null) => (value === null ? NOTHING : signed(value));
export const formatPercent = (value: number | null) => (value === null ? NOTHING : signed(value, "%"));

export function formatVolume(value: number | null): string {
  if (value === null) return NOTHING;
  if (value >= 99_99_500) return `${short.format(value / 1_00_00_000)} crore`;
  if (value >= 1_00_000) return `${short.format(value / 1_00_000)} lakh`;
  return whole.format(value);
}

export const formatTime = (time: string | number | Date) => clock.format(new Date(time));
export const formatTimeSeconds = (time: string | number | Date) => clockSeconds.format(new Date(time));
export const formatDay = (time: string | number | Date) => day.format(new Date(time));

const long = inIndia({ weekday: "long", day: "numeric", month: "long" });
export const formatLongDay = (time: string | number | Date) => long.format(new Date(time));

/** "11:32" today, "Fri, 18 Dec, 15:30" on another day. */
export function formatWhen(time: string | number | Date, now: string | number | Date = Date.now()): string {
  return formatDay(time) === formatDay(now) ? formatTime(time) : `${formatDay(time)}, ${formatTime(time)}`;
}
