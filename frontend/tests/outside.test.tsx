import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { readFileSync } from "node:fs";
import { OutsideChart } from "@/components/OutsideChart";
import { dayCandles, fromChartSymbol, priceTable, sensexChart, tableHeight } from "@/lib/outside";

const shares = [{ symbol: "M&M", name: "Mahindra & Mahindra" }, { symbol: "TCS", name: "Tata Consultancy Services" }, { symbol: "NIFTY 50", name: "Nifty 50", kind: "index" }, { symbol: "BSE", name: "BSE Ltd" }];
vi.mock("@/components/MarketProvider", () => ({ useMarket: () => ({ instruments: shares.map((s) => ({ kind: "equity", groups: "kind" in s ? [] : ["NIFTY50"], priced: true, ...s })), stories: {}, epoch: 1 }), getJson: async () => [] }));
vi.mock("@/components/DeskProvider", () => ({ useDesk: () => ({ desk: null }) }));
const { OutsideMarket } = await import("@/components/OutsideMarket");
afterEach(cleanup);

const settings = (url: string) => JSON.parse(decodeURIComponent(url.split("#")[1]!));

test("the outside table asks for the Bombay listing of each share, and leads back to this site", () => {
  const asked = settings(priceTable("Nifty 50", shares.slice(0, 2), "https://t.example"));
  expect(asked.symbolsGroups[0].symbols).toEqual([{ name: "BSE:M_M", displayName: "Mahindra & Mahindra" }, { name: "BSE:TCS", displayName: "Tata Consultancy Services" }]);
  expect(asked.largeChartUrl).toBe("https://t.example/stock");
  expect(tableHeight(50)).toBeGreaterThan(50 * 36);
});
test("a share that comes back from the table is found by its outside spelling", () => {
  expect(fromChartSymbol("BSE:M_M", ["TCS", "M&M"])).toBe("M&M");
  expect(fromChartSymbol("BSE:SOMETHING", ["TCS", "M&M"])).toBeUndefined();
  expect(fromChartSymbol(null, ["TCS"])).toBeUndefined();
});
test("visitors see the Sensex and the shares from TradingView, or what the news says", async () => {
  render(<OutsideMarket />);
  expect(screen.getByTitle(/Sensex/).getAttribute("src")).toContain("BSE%3ASENSEX");
  const table = settings(screen.getByTitle(/Closing prices/).getAttribute("src")!);
  expect(table.symbolsGroups[0].symbols.map((s: { name: string }) => s.name)).toEqual(["BSE:M_M", "BSE:TCS"]); // no index and not BSE Ltd: only the NSE has those
  expect(screen.getByRole("link", { name: "BSE Ltd" }).getAttribute("href")).toBe("/stock/BSE");
  expect(screen.getAllByRole("link", { name: "TradingView" }).length).toBeGreaterThan(0);
  expect(screen.getByText(/can be one or two trading days old/)).toBeTruthy();
  await userEvent.click(screen.getByRole("button", { name: "News" }));
  expect(screen.getByRole("heading", { name: "What the news says" })).toBeTruthy();
  expect(screen.queryByTitle(/Closing prices/)).toBeNull();
});
test("a share that trades only on the NSE says so in place of an empty chart", () => {
  render(<OutsideChart symbol="BSE" name="BSE Ltd" />);
  expect(screen.queryByTitle(/Daily price chart/)).toBeNull();
  expect(screen.getByText(/only on the NSE/)).toBeTruthy();
});
test("a frame from TradingView says what is coming until it is there", () => {
  render(<OutsideChart symbol="TCS" name="Tata Consultancy Services" />);
  expect(screen.getByText("Getting the chart from TradingView.")).toBeTruthy();
});
test("the site's own rule lets TradingView's frames in, and nobody else's", () => {
  const rule = readFileSync("../deploy/Caddyfile", "utf8").match(/frame-src ([^;]+);/)![1]!.split(" ");
  for (const url of [sensexChart, dayCandles("TCS"), priceTable("Nifty 50", [], "https://t.example")]) expect(rule).toContain(new URL(url).origin);
  for (const allowed of rule) expect(allowed).toMatch(/^https:\/\/[a-z]+\.tradingview(-widget)?\.com$/);
});
