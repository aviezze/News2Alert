import { readFileSync } from "node:fs";
import { Stock } from "@/components/Stock";

/** Plain files need one page for each share, made beforehand. Node makes them when they are asked for. */
export function generateStaticParams() {
  if (!process.env.PAGES_ONLY) return [];
  const [head, ...rows] = readFileSync(process.env.PAGES_ONLY, "utf8").trim().split(/\r?\n/);
  const at = head!.split(",").indexOf("symbol");
  return rows.map((row) => ({ symbol: row.split(",")[at]! }));
}

export default async function StockPage({ params }: { params: Promise<{ symbol: string }> }) {
  return <Stock symbol={decodeURIComponent((await params).symbol)} />;
}
