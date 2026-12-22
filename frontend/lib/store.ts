import type { Message, NewsItem, Note, Point, Quote, Shock, Status, Story } from "./types";

export interface State {
  status: Status | null;
  quotes: Record<string, Quote>;
  lines: Record<string, Point[]>;
  news: Record<string, NewsItem>;
  shocks: Record<string, Shock>;
  stories: Record<string, Story>;
  storiesLoaded: boolean; // before that, nobody can say that there are none
  told: Story[]; // news alerts that have just arrived, newest last
  notes: Note[]; // the reader's own alerts that are on screen
  ringing: Shock[]; // pop-ups on screen, newest last
}

export type Action =
  | Message
  | { type: "lines"; lines: Record<string, Point[]> } // minute bars: start of the minute, closing price
  | { type: "stories"; stories: Story[] }
  | { type: "dismiss"; id: string }
  | { type: "withdraw" };

export const initial: State = { status: null, quotes: {}, lines: {}, news: {}, shocks: {}, ringing: [], notes: [], stories: {}, storiesLoaded: false, told: [] };

const MOST_NEWS = 600;
const MOST_RINGING = 3;
const MOST_TOLD = 12; // some of them the reader does not want

const MINUTE = 60_000;
const IST = 5.5 * 60 * MINUTE;
const minuteOf = (t: number) => Math.floor(t / MINUTE);
const dayOf = (t: number) => Math.floor((t + IST) / (24 * 60 * MINUTE));

function extend(line: Point[] | undefined, quote: Quote): Point[] {
  const time = Date.parse(quote.event_time);
  const point: Point = [time, quote.price];
  const last = line?.at(-1);
  if (!line || !last || time < last[0] || dayOf(time) !== dayOf(last[0])) return [point];
  if (minuteOf(time) === minuteOf(last[0])) return [...line.slice(0, -1), point];
  return [...line, point];
}

function addQuotes(state: State, quotes: Quote[]): Pick<State, "quotes" | "lines"> {
  const next = { quotes: { ...state.quotes }, lines: { ...state.lines } };
  for (const quote of quotes) {
    next.quotes[quote.symbol] = quote;
    next.lines[quote.symbol] = extend(next.lines[quote.symbol], quote);
  }
  return next;
}

function without<T>(record: Record<string, T>, gone: (key: string) => boolean): Record<string, T> {
  return Object.keys(record).some(gone) ? Object.fromEntries(Object.entries(record).filter(([key]) => !gone(key))) : record;
}

export function reduce(state: State, action: Action): State {
  switch (action.type) {
    case "snapshot":
      return { ...state, status: action.status, ...addQuotes({ ...state, quotes: {} }, action.quotes) };

    case "quotes": {
      const arrived = new Set(action.quotes.map((q) => q.symbol));
      const status = state.status && {
        ...state.status,
        unavailable: without(state.status.unavailable, (symbol) => arrived.has(symbol)),
      };
      return { ...state, status, ...addQuotes(state, action.quotes) };
    }

    case "shocks": {
      const shocks = { ...state.shocks };
      for (const shock of action.items) shocks[shock.id] = shock;
      const notes = action.notes?.length ? [...state.notes, ...action.notes].slice(-MOST_RINGING) : state.notes;
      const arrived = action.stories ?? [];
      const stories = arrived.length ? { ...state.stories, ...Object.fromEntries(arrived.map((s) => [s.id, s])) } : state.stories;
      const told = arrived.length ? [...state.told, ...arrived].slice(-MOST_TOLD) : state.told;
      if (!action.alert) return { ...state, notes, stories, told, shocks, ringing: state.ringing.map((s) => shocks[s.id] ?? s) };
      const fresh = new Set(action.items.map((s) => s.id));
      return { ...state, notes, stories, told, shocks, ringing: [...state.ringing.filter((s) => !fresh.has(s.id)), ...action.items].slice(-MOST_RINGING) };
    }

    case "dismiss":
      return { ...state, ringing: state.ringing.filter((s) => s.id !== action.id), notes: state.notes.filter((n) => n.id !== action.id), told: state.told.filter((s) => s.id !== action.id) };

    case "stories":
      return { ...state, storiesLoaded: true, stories: { ...state.stories, ...Object.fromEntries(action.stories.map((s) => [s.id, s])) } };

    case "news": {
      const news = { ...state.news };
      for (const item of action.items) news[item.id] = item;
      const all = Object.values(news);
      if (all.length <= MOST_NEWS) return { ...state, news };
      all.sort((a, b) => Date.parse(b.published_at) - Date.parse(a.published_at));
      return { ...state, news: Object.fromEntries(all.slice(0, MOST_NEWS).map((n) => [n.id, n])) };
    }

    case "status":
      return {
        ...state,
        status: action.status,
        quotes: without(state.quotes, (symbol) => symbol in action.status.unavailable),
      };

    case "lines": {
      const lines = { ...state.lines };
      for (const [symbol, bars] of Object.entries(action.lines)) {
        const quote = state.quotes[symbol];
        if (!quote) continue;
        const until = Date.parse(quote.event_time);
        const history = bars.map(([start, close]): Point => [start + MINUTE, close]).filter(([t]) => t <= until);
        const covered = history.at(-1)?.[0] ?? -Infinity;
        lines[symbol] = [...history, ...(lines[symbol] ?? []).filter(([t]) => t > covered)];
      }
      return { ...state, lines };
    }

    case "withdraw": {
      const last = Object.fromEntries(Object.values(state.quotes).map((q) => [q.symbol, q.event_time]));
      return {
        ...state,
        quotes: {},
        status: state.status && { ...state.status, unavailable: { ...state.status.unavailable, ...last } },
      };
    }
  }
}
