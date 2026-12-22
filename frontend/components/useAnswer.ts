import { useEffect, useState } from "react";
import { getJson, useMarket } from "./MarketProvider";

const AGAIN = 60_000;

/** Fetches something small, again every minute and after every reconnection. undefined: still loading. null: unavailable. */
export function useAnswer<T>(path: string): T | null | undefined {
  const { epoch } = useMarket();
  const [found, setFound] = useState<{ path: string; data: T | null }>();
  useEffect(() => {
    if (epoch === 0) return;
    let current = true;
    const load = () => void getJson<T>(path).then((data) => { if (current) setFound((old) => (data === null && old?.path === path ? old : { path, data })); });
    load();
    const timer = setInterval(load, AGAIN);
    return () => { current = false; clearInterval(timer); };
  }, [path, epoch]);
  return found?.path === path ? found.data : undefined;
}
