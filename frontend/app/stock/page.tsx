"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useMarket } from "@/components/MarketProvider";
import { stockPath } from "@/lib/news";
import { fromChartSymbol } from "@/lib/outside";

/** A click on a share in TradingView's table arrives here, with the share in TradingView's spelling. */
export default function Page() {
  const { instruments } = useMarket();
  const router = useRouter();
  useEffect(() => {
    if (instruments.length === 0) return;
    const symbol = fromChartSymbol(new URLSearchParams(location.search).get("tvwidgetsymbol"), instruments.map((i) => i.symbol));
    router.replace(symbol ? stockPath(symbol) : "/");
  }, [instruments, router]);
  return <div className="wrap mt-4"><h1 className="text-3xl font-semibold">Opening the share</h1></div>;
}
