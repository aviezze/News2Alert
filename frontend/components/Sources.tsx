"use client";

import { formatTime, formatWhen } from "@/lib/format";
import { providerName } from "@/lib/notice";
import type { Provider } from "@/lib/types";
import type { NewsStatus } from "@/lib/types";
import { useMe } from "./Gate";
import { useMarket } from "./MarketProvider";

const STATES: Record<Provider["state"], string> = {
  up: "Working", connecting: "Connecting", down: "Not answering", rate_limited: "Limiting requests", standby: "On standby",
};
const LABELS = { LIVE: "Live", DELAYED: "Delayed", DEMO: "Demo" };

export function Sources() {
  const { status, quotes, instruments, linked } = useMarket();
  const { owner } = useMe();
  if (!status) return <p className="wrap mt-8 text-soft">Waiting for News2Alert to answer.</p>;
  if (!owner) return (
    <div className="wrap mt-4">
      <h1 className="text-3xl font-semibold">Data sources</h1>
      <div className="mt-8 grid gap-x-16 gap-y-14 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]"><NewsSources news={status.news} /></div>
    </div>
  );
  const facts: [string, string][] = [
    ["Connection to this page", linked ? "Connected" : "Lost"],
    ["Price service", status.worker_alive ? "Running" : "Stopped"],
    ["Prices on screen", `${Object.keys(quotes).length} of ${instruments.filter((i) => i.priced).length}`],
    ["Alert service", !status.radar ? "Stopped" : status.radar.learning ? `Learning, ${status.radar.learned} of ${status.radar.followed} shares` : `Watching ${status.radar.learned} of ${status.radar.followed} shares`],
    ["Holiday calendar", status.market.confirmed ? "Loaded for this year" : status.market.note],
  ];
  return (
    <div className="wrap mt-4 grid gap-x-16 gap-y-14 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
      <section>
        <h1 className="text-3xl font-semibold">Data sources</h1>
        <ul className="mt-3 divide-y divide-line">
          {status.providers.map((p) => (
            <li key={p.name} className="grid gap-x-6 gap-y-1 py-3 sm:grid-cols-[1fr_auto]">
              <div>
                <p><span className="font-semibold">{providerName(p.name)}</span> <span className="text-soft">{LABELS[p.quality]} prices</span></p>
                {p.detail && <p className="text-soft">{p.detail}</p>}
              </div>
              <div className="sm:text-right">
                <p className={p.state === "up" ? "text-up-text" : p.state === "down" || p.state === "rate_limited" ? "text-down-text" : "text-soft"}>{STATES[p.state]}</p>
                <p className="text-sm text-soft">
                  {p.last_update ? `Last update ${formatWhen(p.last_update)}` : "No update yet"}
                  {p.retry_at && `, next try ${formatTime(p.retry_at)}`}
                </p>
              </div>
            </li>
          ))}
          {status.providers.length === 0 && <li className="py-3 text-soft">The price service is not reporting any sources.</li>}
        </ul>
      </section>
      <section>
        <h2 className="text-2xl font-semibold">System</h2>
        <dl className="mt-3 divide-y divide-line">
          {facts.map(([name, value]) => (
            <div key={name} className="flex justify-between gap-6 py-3"><dt className="text-soft">{name}</dt><dd className="text-right">{value}</dd></div>
          ))}
        </dl>
      </section>
      <NewsSources news={status.news} />
    </div>
  );
}

const NEWS_STATES = { waiting: "Starting", up: "Working", down: "Not answering", off: "Off" };
const MODEL_STATES = { off: "Not in use", waiting: "Waiting its turn", downloading: "Downloading", ready: "Ready", failed: "Failed, will try again" };
const TEST_SETS: Record<string, string> = {
  "us-tweets": "Finance tweets, mostly about US shares",
  "indian-examples": "Indian and Hinglish examples written for this project",
};
const colourOf = (state: string) => (state === "up" || state === "ready" ? "text-up-text" : state === "down" || state === "failed" ? "text-down-text" : "text-soft");
const often = (seconds: number) => (seconds < 120 ? `${seconds} seconds` : seconds < 3600 ? `${Math.round(seconds / 60)} minutes` : "hour");
const DATES = ["nse-meetings", "nse-actions"];
const READER = { off: "Not set up", up: "Working", resting: "Resting" };
const SECTIONS: Record<string, string> = { "bs-markets": "markets", "bs-companies": "companies", "bs-results": "results", "bs-economy": "economy" };

function NewsSources({ news }: { news: NewsStatus | null }) {
  if (!news) {
    return (
      <section className="lg:col-span-2">
        <h2 className="text-2xl font-semibold">News</h2>
        <p className="mt-3 py-3 text-soft">The news service is not running.</p>
      </section>
    );
  }
  const names = Object.fromEntries(news.models.map((m) => [m.name, m.label]));
  return (
    <>
      <section>
        <h2 className="text-2xl font-semibold">News sources</h2>
        <ul className="mt-3 divide-y divide-line">
          {news.sources.map((s) => (
            <li key={s.name} className="grid gap-x-6 gap-y-1 py-3 sm:grid-cols-[1fr_auto]">
              <div>
                <p><span className="font-semibold">{s.label}</span> {SECTIONS[s.name] && <span className="text-soft">{SECTIONS[s.name]}</span>}</p>
                <p className="text-soft">{s.detail || `${s.name === "demo" ? "A new line" : "Checked"} every ${often(s.every)}`}</p>
              </div>
              <div className="sm:text-right">
                <p className={colourOf(s.state)}>{NEWS_STATES[s.state]}</p>
                <p className="text-sm text-soft">{DATES.includes(s.name) ? "For the calendar" : `${s.items_today} kept today${s.newest_at ? `, newest ${formatWhen(s.newest_at)}` : ""}`}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h2 className="text-2xl font-semibold">How the tone is judged</h2>
        <ul className="mt-3 divide-y divide-line">
          {news.reader && (
            <li className="py-3">
              <p className="flex justify-between gap-6"><span className="font-semibold">Gemini</span> <span className={news.reader.state === "up" ? "text-up-text" : "text-soft"}>{READER[news.reader.state]}</span></p>
              <p className="text-soft">{news.reader.state === "off" ? "Without it, the methods below judge every headline." : `It reads headlines and filings first. ${news.reader.used} of ${news.reader.limit} free questions used today.`}</p>
              {news.reader.detail && <p className="text-soft">{news.reader.detail} Until it answers again, the methods below judge new headlines.</p>}
              {news.reader.read_at && <p className="text-sm text-soft">Last read {formatWhen(news.reader.read_at)}</p>}
            </li>
          )}
          {news.models.every((m) => m.state === "off") && (
            <li className="py-3">
              <p className="flex justify-between gap-6"><span className="font-semibold">Word lists</span> <span className={colourOf("ready")}>In use</span></p>
              <p className="text-soft">This copy runs on a small server, so it judges the tone by words and leaves the models below out.</p>
            </li>
          )}
          {news.models.map((m) => (
            <li key={m.name} className="py-3">
              <p className="flex justify-between gap-6"><span className="font-semibold">{m.label}</span> <span className={colourOf(m.state)}>{MODEL_STATES[m.state]}</span></p>
              {m.detail && <p className="text-soft">{m.detail}</p>}
              {m.progress !== null && <progress value={m.progress} aria-label={`${m.label} download`} className="mt-1.5 block h-1.5 w-full accent-straw" />}
            </li>
          ))}
        </ul>
        {news.accuracy.length > 0 && (
          <table className="mt-5 w-full text-left [&_td]:py-1.5 [&_th]:py-1.5 [&_th]:font-normal">
            <caption className="mb-1 text-left text-soft">How often each one is right, measured on this computer</caption>
            <thead className="border-b border-line text-soft"><tr><th>Tested on</th><th className="text-right">Right</th></tr></thead>
            <tbody>
              {news.accuracy.map((a) => (
                <tr key={a.model + a.test_set} className="border-b border-line/60 align-top">
                  <td><span className="font-semibold">{names[a.model] ?? a.model}</span><br /><span className="text-soft">{TEST_SETS[a.test_set] ?? a.test_set}, {a.items} items</span></td>
                  <td className="text-right">{Math.round(a.accuracy * 100)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}
