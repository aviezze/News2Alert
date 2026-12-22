"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { withNotes } from "@/lib/desk";
import type { Desk } from "@/lib/types";
import { getJson, sendJson, useMarket } from "./MarketProvider";

interface Value { desk: Desk | null; refresh: () => void; save: (method: string, path: string, body?: unknown) => Promise<string | null> }
const Context = createContext<Value>({ desk: null, refresh: () => {}, save: async () => null });
export const useDesk = () => useContext(Context);

/** The reader's own watchlist, alerts and Telegram chat. */
export function DeskProvider({ children }: { children: React.ReactNode }) {
  const { epoch, notes } = useMarket();
  const [desk, setDesk] = useState<Desk | null>(null);
  const refresh = useCallback(() => void getJson<Desk>("/api/desk").then((d) => { if (d) setDesk(d); }), []);
  useEffect(() => { if (epoch > 0) refresh(); }, [epoch, refresh]);
  useEffect(() => { if (notes.length > 0) setDesk((d) => withNotes(d, notes)); }, [notes]);
  const save = useCallback(async (method: string, path: string, body?: unknown) => {
    const answer = await sendJson<Desk>(method, path.startsWith("/") ? path : `/api/desk/${path}`, body);
    if (!answer.ok) return answer.problem;
    setDesk(answer.data);
    return null;
  }, []);
  const value = useMemo(() => ({ desk, refresh, save }), [desk, refresh, save]);
  return <Context value={value}>{children}</Context>;
}
