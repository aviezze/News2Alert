"use client";

import { useDesk } from "./DeskProvider";

export function WatchButton({ symbol }: { symbol: string }) {
  const { desk, save } = useDesk();
  if (!desk) return null;
  const on = desk.watchlist.includes(symbol);
  return (
    <button type="button" aria-pressed={on} className="control" onClick={() => void save("PUT", "watchlist", on ? desk.watchlist.filter((s) => s !== symbol) : [...desk.watchlist, symbol])}>
      {on ? "On your watchlist" : "Add to watchlist"}
    </button>
  );
}
