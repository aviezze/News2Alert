export type Session = "CLOSED" | "PRE_OPEN" | "OPEN" | "CLOSING_AUCTION" | "POST_CLOSE";
export type Quality = "LIVE" | "DELAYED" | "DEMO";

export interface Quote {
  symbol: string;
  price: number;
  prev_close: number | null;
  open: number | null;
  high: number | null;
  low: number | null;
  volume: number | null;
  change: number | null;
  change_pct: number | null;
  event_time: string;
  received_time: string;
  source: string;
  quality: Quality;
  note?: string;
}

export interface Provider {
  name: string;
  quality: Quality;
  state: "connecting" | "up" | "down" | "rate_limited" | "standby";
  detail: string;
  last_update: string | null;
  retry_at: string | null;
}

export interface Phase { session: Session; start: string; end: string }

export interface Status {
  data_mode: "real" | "demo";
  market: { session: Session; label: string; is_open: boolean; now: string; next_change: string; confirmed: boolean; note: string };
  day: { date: string; phases: Phase[] };
  worker_alive: boolean;
  providers: Provider[];
  replay: { kind: "recorded" | "simulated"; label: string; speed: number; max_silence: number } | null;
  unavailable: Record<string, string | null>;
  news: NewsStatus | null;
  radar: RadarStatus | null;
}

export type Tone = "BULLISH" | "BEARISH" | "NEUTRAL" | "MIXED";
/** What Gemini makes of a story for one share. */
export interface Reading { event: string; claim: "official" | "report" | "rumour" | "opinion"; tone: Tone; impact: number; reason: string; agreed: boolean | null }
export type NewsKind = "news" | "filing" | "official" | "social";

export interface NewsItem {
  id: string;
  source: string;
  label: string;
  kind: NewsKind;
  title: string;
  url: string | null;
  author: string | null;
  published_at: string;
  seen_at: string;
  symbols: string[];
  market: boolean;
  tone: Tone;
  confidence: number;
  score: number;
  model: "finbert" | "twitter-roberta" | "small" | "words" | "gemini";
  routine: string; // the kind of paperwork, for a filing that says nothing new
  readings: Record<string, Reading>; // by share
  promo: string[];
  reach: number;
  also: string[];
  simulated: boolean;
}

export interface NewsStatus {
  sources: {
    name: string; label: string; state: "waiting" | "up" | "down" | "off"; detail: string; every: number;
    checked_at: string | null; newest_at: string | null; items_today: number;
  }[];
  models: { name: string; label: string; state: "off" | "waiting" | "downloading" | "ready" | "failed"; detail: string; progress: number | null }[];
  accuracy: { model: string; test_set: string; items: number; accuracy: number; macro_f1: number }[];
  reader: { state: "off" | "up" | "resting"; detail: string; used: number; limit: number; read_at: string | null } | null;
}

export interface ToneSummary {
  items: number; bullish: number; bearish: number; neutral: number; promotional: number; score: number | null;
}

export interface Activity { symbol: string; score: number; reasons: string[]; posts: number }

export interface StockDetails { symbol: string; news_tone: ToneSummary; social_tone: ToneSummary; activity: Activity | null }

export type Severity = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";

export interface Shock {
  id: string;
  symbol: string;
  severity: Severity;
  direction: -1 | 0 | 1;
  score: number;
  move: number;
  started_at: string;
  peak_at: string;
  ended_at: string | null;
  reasons: string[];
  causes: { title: string; url: string | null; label: string; published_at: string }[];
  simulated: boolean;
}

export interface RadarStatus {
  followed: number; learned: number; learning: boolean; past_days: number; past_alerts_per_day: number | null; pattern_ready: boolean;
  activity: Activity[]; checked_at: string | null;
}

export type Action = "BUY" | "ACCUMULATE" | "HOLD" | "REDUCE" | "SELL" | "AVOID";
export type Profile = "conservative" | "moderate" | "aggressive";

export interface Signal {
  symbol: string; action: Action; score: number; price: number; stop: number | null; target: number | null;
  odds: { right: number; cases: number; usual: number } | null; reasons: { text: string; points: number }[];
}

export interface Signals {
  status: {
    followed: number; learned: number; learning: boolean; checked_at: string | null; tested: number; beat_holding: number;
    accuracy: { first_year: number; last_year: number; forecasts: number; right: number; always_up: number; error: number; error_no_change: number } | null;
  } | null;
  profile: Profile; items: Signal[];
}

export interface SignalHistory {
  calls: { day: string; action: Action; price: number; later: number | null; right: boolean | null; live: boolean }[];
  right: number; judged: number;
}

export interface Backtest {
  days: string[]; strategy: number[]; hold: number[]; strategy_return: number; hold_return: number; strategy_fall: number; hold_fall: number;
  strategy_sharpe: number | null; hold_sharpe: number | null; costs: number; time_invested: number;
  trades: { bought: string; buy_price: number; sold: string | null; sell_price: number; profit: number }[];
}

export type RuleKind = "price_above" | "price_below" | "news_good" | "news_bad" | "unusual";
export interface Rule { id: string; symbol: string; kind: RuleKind; value: number | null; created_at: string; fired_at: string | null; said: string | null }
export interface Note { id: string; symbol: string; text: string; at: string }
export interface PhoneAlerts { shocks_from: Severity | "OFF"; only_watchlist: boolean; brief: boolean }
export interface Desk {
  watchlist: string[]; rules: Rule[]; phone: PhoneAlerts;
  chat: { name: string; paused: boolean } | null; bot: string | null; bot_problem: string; email: boolean;
}

export interface Mention { id: string; title: string; url: string | null; label: string; published_at: string }
export interface Rumour {
  id: string; symbol: string; topic: string; status: "UNCONFIRMED" | "CONFIRMED" | "DENIED" | "CLARIFIED" | "NO_ANSWER";
  reports: Mention[]; asked: Mention | null; answer: Mention | null; started_at: string; changed_at: string;
}
export interface DateEvent { symbol: string; kind: string; day: string; title: string; url: string | null; filed_at: string }
export interface Told { symbol: string; title: string; url: string | null; label: string; published_at: string; tone: Tone; impact: number | null; reason: string; note?: string }
export interface Brief {
  part: "morning" | "evening"; day: string; at: string; since: string; overview: string; stories: Told[]; more: Told[]; rumours: Rumour[]; answered: Rumour[]; dates: DateEvent[];
}
export interface Answer { text: string; by: "gemini" | "facts"; left: number; sources: { n: number; kind: string; text: string; url: string | null; label: string; at: string | null }[] }

/** An important headline, or a burst of posts. */
export interface Story {
  id: string; symbol: string; severity: Severity; direction: -1 | 0 | 1; title: string; url: string | null; label: string;
  published_at: string; at: string; reasons: string[];
}

export interface ShareTone {
  symbol: string; news: ToneSummary; social: ToneSummary;
  newest: { title: string; url: string | null; label: string; published_at: string } | null;
}

export interface Instrument { symbol: string; name: string; sector: string; kind: "index" | "equity"; groups: string[]; priced: boolean }

/** Time in milliseconds, price. */
export type Point = [number, number];

export type Message =
  | { type: "snapshot"; status: Status; quotes: Quote[] }
  | { type: "quotes"; quotes: Quote[] }
  | { type: "news"; items: NewsItem[] }
  | { type: "shocks"; items: Shock[]; alert: boolean; notes?: Note[]; stories?: Story[] }
  | { type: "status"; status: Status };
