import { useEffect, useState } from "react";
import { useMarket } from "./MarketProvider";

/** Fetches stored stories, and again after every reconnection. Live ones arrive through the socket. */
export function useNews(query: string): "loading" | "ready" | "failed" {
  const { epoch, loadNews } = useMarket();
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  useEffect(() => {
    if (epoch === 0) return;
    let current = true;
    void loadNews(query).then((ok) => { if (current) setState(ok ? "ready" : "failed"); });
    return () => { current = false; };
  }, [epoch, loadNews, query]);
  return state;
}
