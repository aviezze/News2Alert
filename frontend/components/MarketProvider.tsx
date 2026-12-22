"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useReducer, useState } from "react";
import { openFeed } from "@/lib/socket";
import { initial, reduce, type State } from "@/lib/store";
import type { Instrument, NewsItem, Point, Quote, Shock, Status, Story } from "@/lib/types";
import { useMe } from "./Gate";

/** How long frozen prices may stay on screen after the connection drops. */
const WITHDRAW_AFTER = 30_000;

interface Market extends State { instruments: Instrument[]; linked: boolean; tried: boolean; epoch: number; loadNews: (query: string) => Promise<boolean>; dismiss: (id: string) => void }

const Context = createContext<Market>({ ...initial, instruments: [], linked: false, tried: false, epoch: 0, loadNews: async () => false, dismiss: () => {} });
export const useMarket = () => useContext(Context);

export function apiUrl(): string {
  return process.env.NEXT_PUBLIC_API_URL ?? location.origin; // Caddy serves the pages and the API at one address
}

export async function getJson<T>(path: string): Promise<T | null> {
  try {
    const response = await fetch(apiUrl() + path, { cache: "no-store", credentials: "include" });
    return response.ok ? ((await response.json()) as T) : null;
  } catch {
    return null;
  }
}

/** Saves a change. Returns the answer, or what went wrong. */
export async function sendJson<T>(method: string, path: string, body?: unknown): Promise<{ ok: true; data: T } | { ok: false; problem: string }> {
  try {
    const response = await fetch(apiUrl() + path, { method, credentials: "include", headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
    const data = await response.json();
    if (response.ok) return { ok: true, data: data as T };
    return { ok: false, problem: typeof data.detail === "string" ? data.detail : "That could not be saved. Check what you typed." };
  } catch {
    return { ok: false, problem: "That could not be saved. News2Alert is not answering." };
  }
}

export function MarketProvider({ children }: { children: React.ReactNode }) {
  const { owner } = useMe();
  const [state, dispatch] = useReducer(reduce, initial);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [linked, setLinked] = useState(false);
  const [tried, setTried] = useState(false);

  const [epoch, setEpoch] = useState(0); // counts connections, so pages can fetch what they missed

  const loadNews = useCallback(async (query: string) => {
    const items = await getJson<NewsItem[]>(`/api/news?${query}`);
    if (items) dispatch({ type: "news", items });
    return items !== null;
  }, []);

  const dismiss = useCallback((id: string) => dispatch({ type: "dismiss", id }), []);

  useEffect(() => {
    let withdraw: ReturnType<typeof setTimeout> | undefined;
    const patience = setTimeout(() => setTried(true), 2_500);

    /** Each part shows as soon as it is here. The day's lines can take a while, and the tiles do not need them. */
    async function loadDetails() {
      const load = async <T,>(path: string, show: (found: T) => void) => { const found = await getJson<T>(path); if (found) show(found); };
      await load<Instrument[]>("/api/instruments", setInstruments);
      void load<Story[]>("/api/stories", (stories) => dispatch({ type: "stories", stories }));
      if (!owner) return;
      void load<Record<string, Point[]>>("/api/sparklines", (lines) => dispatch({ type: "lines", lines }));
      void load<Shock[]>("/api/shocks", (items) => dispatch({ type: "shocks", items, alert: false }));
    }

    const close = openFeed(apiUrl().replace(/^http/, "ws") + "/ws", {
      onMessage(message) {
        dispatch(message);
        if (message.type === "snapshot") {
          setEpoch((n) => n + 1);
          void loadDetails();
        }
      },
      async ask() {
        if (owner) { const found = await getJson<{ status: Status; quotes: Quote[] }>("/api/quotes"); return found && { type: "snapshot", ...found }; }
        const status = await getJson<Status>("/api/status");
        return status && { type: "snapshot", status, quotes: [] };
      },
      onLink(up) {
        setLinked(up);
        clearTimeout(withdraw);
        if (!up) withdraw = setTimeout(() => dispatch({ type: "withdraw" }), WITHDRAW_AFTER);
      },
    });
    return () => { close(); clearTimeout(withdraw); clearTimeout(patience); };
  }, [owner]);

  const value = useMemo(() => ({ ...state, instruments, linked, tried, epoch, loadNews, dismiss }), [state, instruments, linked, tried, epoch, loadNews, dismiss]);
  return <Context value={value}>{children}</Context>;
}
