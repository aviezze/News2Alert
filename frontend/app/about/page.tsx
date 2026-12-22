"use client";

import { useMe } from "@/components/Gate";

const PARTS: [string, string[]][] = [ // for the owner
  ["Prices", ["Prices come from Yahoo Finance and are up to 20 minutes late. When a price is missing, the app says so and does not guess."]],
  ["News and tone", ["Headlines come from Business Standard, NSE, RBI and SEBI, and public posts from Bluesky. Gemini reads each headline: whether it is really about the company, whether it is good or bad for its business, and how much it matters. Important ones are read twice, by two models. If they disagree, the story is called mixed.", "Until Gemini has read a headline, and always for posts, simpler methods judge the tone. It never says what the share will do."]],
  ["Rumours", ["A newspaper report from unnamed sources stays unconfirmed until the company answers with a filing at the exchange. Posts by people never open one."]],
  ["Questions", ["Answers use only the news stored here from the last 30 days. Every number has to stand in a source, or the sentence is left out. It never says whether to buy or sell."]],
  ["Sudden moves", ["An alert compares a share with its own last 60 days: the size of the move, how fast it came, how heavy the trading is, and what the news says. The Nifty’s own move is taken off first."]],
  ["Unusual activity", ["A number from 0 to 100 for copied posts, new accounts, promises of sure profit, and jumps without news. It is not a claim about anyone, and the reason can be harmless."]],
  ["Signals", ["The score adds up the chart (up to 50 points), a price model (20), news (15) and a sudden move today (15). It takes points off for unusual activity and for wild swings. Your risk profile sets how high the score must be.", "The price model is judged only on years it had not seen. It has been no better than always saying “up”. The Signals page shows the current figures."]],
  ["Backtest", ["Trades happen at the next day’s opening price and pay STT, stamp duty, exchange fees, GST, a depository charge and a 0.05% price gap. Only today’s large companies are tested, which makes holding them look better than it was."]],
];

const FOR_VISITORS: [string, string[]][] = [
  ...PARTS.slice(1, 4),
  ["Alerts", ["An alert comes when a story clearly matters to a company, such as results far from what was expected, a senior person leaving or a SEBI order. Gemini rates that, and fixed rules do it when Gemini does not answer. An alert also comes when far more is written about a share than is usual at that hour.", "How important it is depends on that rating and on how much is being written. After an alert, the same share stays quiet for six hours unless something more serious comes out."]],
  ["Good and bad", ["“Reads good” and “reads bad” describe the headline. The price can go either way, and often has already moved."]],
  ["Why there are no buy or sell calls", ["SEBI does not let educational sites use the prices of the last 30 days to suggest what a named share will do. A buy or sell call made today does exactly that."]],
  ["Prices and charts", ["They come from TradingView and show the end of each day on the Bombay exchange. The table can be one or two trading days old. This site shows no prices of its own, because that needs a licence from the exchange."]],
];

export default function Page() {
  const { owner } = useMe();
  return (
    <div className="wrap mt-4">
      <h1 className="text-3xl font-semibold">How it works</h1>
      <div className="mt-6 max-w-[68ch] space-y-8">
        {(owner ? PARTS : FOR_VISITORS).map(([title, texts]) => (
          <section key={title}><h2 className="text-2xl font-semibold">{title}</h2>{texts.map((t) => <p key={t} className="mt-2">{t}</p>)}</section>
        ))}
      </div>
    </div>
  );
}
