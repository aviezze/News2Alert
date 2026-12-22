import { useCallback, useEffect, useState } from "react";
import type { Profile, Signals } from "@/lib/types";
import { getJson, useMarket } from "./MarketProvider";

const KEY = "risk-profile";
const PROFILES: Profile[] = ["conservative", "moderate", "aggressive"];

/** The signals for the reader's risk profile, which this browser remembers. */
export function useSignals() {
  const { epoch } = useMarket();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [signals, setSignals] = useState<Signals | null>(null);
  useEffect(() => {
    let saved: string | null = null;
    try { saved = localStorage.getItem(KEY); } catch { /* not allowed here */ }
    setProfile(PROFILES.find((p) => p === saved) ?? "moderate");
  }, []);
  useEffect(() => {
    if (!profile || epoch === 0) return;
    let current = true;
    const load = () => void getJson<Signals>(`/api/signals?profile=${profile}`).then((s) => { if (current && s) setSignals(s); });
    load();
    const timer = setInterval(load, 30_000);
    return () => { current = false; clearInterval(timer); };
  }, [profile, epoch]);
  const choose = useCallback((next: Profile) => {
    setProfile(next);
    try { localStorage.setItem(KEY, next); } catch { /* not allowed here */ }
  }, []);
  return { profile: profile ?? "moderate", choose, signals };
}
