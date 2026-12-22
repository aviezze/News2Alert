import { chartSymbol } from "./people";

/** TradingView's free frames. It may show exchange prices to the public; this site may not. */
const frame = (widget: string, settings: object) => `https://s.tradingview.com/embed-widget/${widget}/?locale=en#${encodeURIComponent(JSON.stringify(settings))}`;

// tokens.css as hex: another site's frame cannot read ours.
const GROUND = "#131e20", PANEL = "#1a272a", STRAW = "#e1d0a1";
const LOOK = { locale: "en", colorTheme: "dark", isTransparent: false, width: "100%", height: "100%" };

export const dayCandles = (symbol: string) => frame("advanced-chart", {
  symbol: chartSymbol(symbol), interval: "D", theme: "dark", style: "1", locale: "en", timezone: "Asia/Kolkata", width: "100%", height: "100%", autosize: true,
  hide_side_toolbar: true, hide_top_toolbar: true, allow_symbol_change: false, save_image: false, calendar: false, support_host: "https://www.tradingview.com",
});

export const sensexChart = frame("symbol-overview", {
  ...LOOK, symbols: [["BSE Sensex", "BSE:SENSEX|3M"]], autosize: true, chartType: "area", dateRanges: ["1m|1D", "3m|1D", "12m|1D", "60m|1W"],
  hideSymbolLogo: true, hideMarketStatus: true, scalePosition: "right", backgroundColor: PANEL, gridLineColor: "rgba(255, 255, 255, 0.05)",
  lineColor: STRAW, lineWidth: 2, topColor: "rgba(225, 208, 161, 0.18)", bottomColor: "rgba(225, 208, 161, 0)",
});

/** `site`: where a click on a share leads, with the share in TradingView's spelling behind it. */
export const priceTable = (name: string, shares: { symbol: string; name: string }[], site: string) => frame("market-quotes", {
  ...LOOK, backgroundColor: GROUND, showSymbolLogo: false, largeChartUrl: `${site}/stock`,
  symbolsGroups: [{ name, symbols: shares.map((s) => ({ name: chartSymbol(s.symbol), displayName: s.name })) }],
});
export const tableHeight = (rows: number) => 56 + rows * 36;

export const fromChartSymbol = (outside: string | null, symbols: string[]) => symbols.find((s) => chartSymbol(s) === outside);
