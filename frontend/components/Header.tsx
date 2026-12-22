"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { formatTimeSeconds, formatWhen } from "@/lib/format";
import { AccountLink, useMe } from "./Gate";
import { useMarket } from "./MarketProvider";

const FOR_VISITORS = [
  { href: "/", name: "Market" },
  { href: "/watchlist", name: "Watchlist" },
  { href: "/brief", name: "Brief" },
  { href: "/alerts", name: "Alerts" },
  { href: "/news", name: "News" },
  { href: "/rumours", name: "Rumours" },
  { href: "/calendar", name: "Calendar" },
];
const PAGES = [
  { href: "/", name: "Market" },
  { href: "/watchlist", name: "Watchlist" },
  { href: "/brief", name: "Brief" },
  { href: "/alerts", name: "Alerts" },
  { href: "/news", name: "News" },
  { href: "/rumours", name: "Rumours" },
  { href: "/calendar", name: "Calendar" },
  { href: "/signals", name: "Signals" },
  { href: "/backtest", name: "Backtest" },
];

export function Header() {
  const path = usePathname();
  const { status } = useMarket();
  const { owner } = useMe();
  const now = useNow();
  const market = status?.market;

  return (
    <header>
      <div className="wrap flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 py-5">
        <div className="flex flex-wrap items-baseline gap-x-7 gap-y-1">
          <Link href="/" className="text-xl font-semibold">News2Alert</Link>
          <nav className="flex flex-wrap gap-x-[1.1rem] [&_a]:whitespace-nowrap">
            {(owner ? PAGES : FOR_VISITORS).map(({ href, name }) => (
              <Link key={href} href={href} aria-current={path === href ? "page" : undefined}
                className="py-2 text-soft hover:text-ink aria-[current]:text-ink">
                {name}
              </Link>
            ))}
          </nav>
        </div>
        <p className="flex flex-wrap items-baseline gap-x-3 text-soft">
          {market && (
            <>
              <span className={market.is_open ? "text-up-text" : "text-ink"}>{market.label}</span>
              <span>{market.note ? `${market.note}. ` : ""}{market.is_open ? "Closes" : "Opens"} {formatWhen(market.next_change)}</span>
            </>
          )}
          <AccountLink />
          <time suppressHydrationWarning>{now ? `${formatTimeSeconds(now)} IST` : ""}</time>
        </p>
      </div>
    </header>
  );
}

function useNow(): number | null {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return now;
}
