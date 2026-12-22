import { dayCandles } from "@/lib/outside";
import { chartSymbol, onlyOnNse } from "@/lib/people";

export function TradingView({ path = "" }: { path?: string }) {
  return <a href={`https://www.tradingview.com/${path}`} target="_blank" rel="noopener noreferrer nofollow" className="underline underline-offset-4">TradingView</a>;
}

/** A frame from TradingView. It can take 20 seconds to come, and covers the line behind it when it is there. */
export function OutsideFrame({ title, src, what, className = "", height }: { title: string; src: string; what: string; className?: string; height?: number }) {
  return (
    <div className={`relative overflow-hidden rounded-xl bg-panel ${className}`} style={{ height }}>
      <p className="absolute inset-x-0 top-24 text-center text-soft">Getting the {what} from TradingView.</p>
      <iframe title={title} loading="lazy" className="relative h-full w-full" src={src} />
    </div>
  );
}

/** TradingView's own free chart. It has the licence to show exchange prices to the public; this site has not. */
export function OutsideChart({ symbol, name }: { symbol: string; name: string }) {
  if (onlyOnNse(symbol)) return <p className="panel px-4 py-5">There is no chart for {name}. Its shares trade only on the NSE, and TradingView’s free charts cover the Bombay exchange.</p>;
  return (
    <figure>
      <OutsideFrame title={`Daily price chart of ${name} on the Bombay exchange`} what="chart" className="h-[26rem]" src={dayCandles(symbol)} />
      <figcaption className="mt-2 text-sm text-soft">
        Chart by <TradingView path={`symbols/${chartSymbol(symbol).replace(":", "-")}/`} />, with prices from the Bombay exchange at the end of each day.
      </figcaption>
    </figure>
  );
}
