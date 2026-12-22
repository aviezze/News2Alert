# News2Alert architecture

## System

```mermaid
flowchart LR
  subgraph SRC["Data sources"]
    P1["yfinance<br/>DELAYED"]
    P2["Recorded days<br/>DEMO"]
    N1["News, NSE filings, RBI, SEBI<br/>RSS"]
    S1["Bluesky<br/>open search"]
  end
  subgraph ING["Taking it in"]
    PR["worker<br/>prices"]
    TX["news<br/>clean, remove doubles,<br/>match to shares, judge the tone,<br/>note dates"]
    GE["Gemini<br/>company, impact, tone, reason"]
  end
  subgraph ML["Working it out"]
    RA["radar<br/>sudden moves, news alerts,<br/>rumours, briefs, unusual activity"]
    SG["signals<br/>forecast, score, backtest"]
  end
  subgraph STO["Storage"]
    DB[("PostgreSQL<br/>with TimescaleDB if it is there")]
    RD[("Redis<br/>pub/sub, cache")]
  end
  API["api<br/>REST and WebSocket"]
  WEB["frontend<br/>Next.js pages"]
  BOT["bot<br/>Telegram"]
  P1 --> PR
  P2 --> PR
  N1 --> TX
  S1 --> TX
  TX <--> GE
  PR --> DB
  PR --> RD
  TX --> DB
  TX --> RD
  DB --> RA
  RD --> RA
  RA --> DB
  RA --> RD
  DB --> SG
  RD --> SG
  SG --> DB
  SG --> RD
  DB --> API
  RD --> API
  API --> WEB
  RD --> BOT
```

`worker`, `news`, `radar`, `signals`, `bot`, `api` and `frontend` are services in `docker-compose.yml`.

## Two views

| | Everyone who signs up | The owner |
|---|---|---|
| Who | Anyone with the address | The first account, made on the computer that runs the site or with the link from the server setup |
| News, tone, news alerts, rumours, calendar, briefs, questions | Yes | Yes |
| Prices and what is worked out from them | Refused by the API | Yes |
| Buy / Accumulate / Hold / Reduce / Sell / Avoid | Refused by the API | Yes |
| Chart | TradingView's embedded chart, which is licensed | Our own |

The API enforces it, not the pages. `VISITORS` in `api.py` lists what visitors may ask for; everything else is closed, so a new address is closed until someone opens it. The live feed leaves prices and moves out before anything is sent. `test_visitors.py` tries every address of the API as a visitor.

## Ways in

Caddy (`web`) is the only service that can be reached. It has three doors and writes the name of the door on every request, over anything the caller sent:

| Door | From | Note |
|---|---|---|
| `local` | This computer, port 3000 on 127.0.0.1 | The only one through which the first account can be made without a code |
| `tunnel` | Cloudflare's tunnel | The visitor's address comes from Cloudflare |
| `web` | A server's ports 80 and 443 | Caddy gets the certificate. The first account needs the code that the setup made |

Without sign-in everyone would be the owner, so a copy with `SIGN_IN=false` answers at the `local` door only.

"See it as others do" on the owner's Account page sets the cookie `news2alert-as-others`. While it is there, `sees_all` in `api.py` says no, and the owner gets the same answers as anyone else. The cookie can only take rights away.

## The small version

For a free host with 512 MB of memory and a tenth of a processor, `cloud.py` runs every part in one process. Redis, Caddy and the pages (plain files, made by `next build` with `PAGES_ONLY`) sit beside it in the same container.

- **Owner:** the account with the email in `OWNER_EMAIL`, set at every start. Without that setting there are no prices and no signals for anyone.
- **Traffic:** a free database counts the bytes that leave it. News is kept in memory too (`news/memory.py`), and prices only in a SQLite file that is gone after a restart (`small_bars.py`).
- **Pages first:** heavy work calls `turns.after_pages()` between its steps and waits while an answer is being made.
- **Restarts:** what the signals learned is saved once a day in the table `lessons`. After a start they are read back, with the days since from Yahoo, so signals do not wait for the learning. The past days and quarter-hours come back from the table `kept_bars` in the same way, so alerts work soon after a start and Yahoo is asked for the past only once per trading day.
- **Yahoo:** about 1,000 requests an hour, so each price is asked for every three to four minutes. When Yahoo answers "too many requests", prices wait for two minutes, then longer each time in a row, and from then on the site asks half as often until its next start. Every page says so while it waits.

## Alerts and Telegram

`radar` looks for two kinds of alert. Sudden moves need prices and go to the owner. News alerts (`radar/stories.py`) use headlines alone and go to everyone who wants them. Messages wait in a Redis list, and `bot` sends them, about 20 a second, waits when Telegram asks it to, and forgets a chat that blocked it. A chat is connected with a link that works once and for 15 minutes.

## Accounts

An account works only when its address is proven: by Google, or by a code sent to it. `proven` in the table `accounts` keeps that. Where neither is set up, the only new account is the owner's, made on the computer that runs the site.

- An address that somebody typed and never proved belongs to nobody. The next person to type it may try, and the first one is signed out.
- When an address is proven for the first time, a password set before (with Google) and a connected Telegram chat are removed, because somebody else may have set them.
- Accounts from before 22 December 2026 have to be proven once.

## Which shares

`market/instruments.csv` lists 200 shares and five indices. `tracked()` is all of them: news, alerts, rumours, the calendar, briefs, questions and Telegram use it. `priced()` is the Nifty 50 and the indices: only these have the app's own prices, sudden moves and signals.

## How a story is read

1. **Filing or news?** Paperwork is recognised by NSE's own subject line (`news/routine.py`) and hidden.
2. **First guess.** A word list or a local model gives a tone at once, so the story shows without delay.
3. **Gemini** (`news/reader.py`) reads it within about 20 seconds if it sounds important or if eight stories are waiting. Ordinary ones wait up to 90 seconds, so that several share one request. For every share in the headline it says whether the story is really about that company, what kind of event it is, whether it is official, a report, a rumour or an opinion, what it means for the business, and an impact from 0 to 3. Wrong links are removed. The source has the last word: only a filing or a regulator is official.
4. **Second opinion.** Stories with impact 2 or 3 go to another model with a sceptical instruction. If the two disagree, the story is mixed, and the lower impact counts.
5. **Alert.** Impact 2 rings as medium, 3 as high (`radar/stories.py`). A story that Gemini has not read after three minutes is judged by its wording instead.

`gemini.py` counts every request in PostgreSQL for the day and in Redis for the minute, so all services share one limit. Background work leaves three requests a minute and part of each day to readers. When a model refuses, it rests and the other one is asked.

**Rumours** (`radar/rumours.py`): a newspaper report from unnamed sources about something that a company has to announce opens one. Posts by people never do. A filing marked as an answer to the news settles it as confirmed, denied or answered. Another filing on the same subject counts as "confirmed" only if both name the same third party.

**Questions** (`desk/ask.py`): Gemini gets the stored headlines, rumours and dates of the last 30 days, numbered. An answer without a source, with a number that no source holds, or with advice is not shown; the plain facts take its place.

## Rules that keep data honest

1. **Every record carries its origin.** `source`, `quality` (LIVE, DELAYED or DEMO), `event_time` and `received_time` are required fields.
2. **DEMO cannot mix with live.** DEMO uses a separate database schema and Redis prefix. A process runs in one or the other.
3. **An old price is not passed off as a new one.** Every price shows its time. While the market trades, a price that is missing or more than 25 minutes old is replaced by "data unavailable".
4. **Replay invents nothing.** It emits recorded bars at the bar's close. It does not draw made-up ticks between them.
5. **News is as old as its publication.** Alerts, briefs and the Lag Lab go by the time a source gives, not by when it was fetched.
6. **No looking ahead.** Only bars that have closed are read. The forecast for a year comes from a model that learned from the years before it.

## Price providers

```python
class PriceProvider(Protocol):
    name: str
    quality: Quality     # LIVE | DELAYED | DEMO
    stall_after: float   # seconds of silence, while the market is open, that count as a failure
    def stream(self, symbols: list[str]) -> AsyncIterator[Update]: ...   # quotes and minute bars
    async def get_history(self, symbol: str, interval: str, start: datetime, end: datetime) -> list[Bar]: ...
```

A broker's feed would be one more class of this kind. No source has both prices and text, so news comes in separately: the feeds are listed in `news/feeds.py`, and `news/bluesky.py` searches Bluesky.

## Signals

The score runs from -100 to 100. It is the sum of these parts (`signals/engine.py`):

| Part | Points | Reads |
|---|---|---|
| Trend | -25 to 25 | The price and the 50-day average against the 200-day average |
| Momentum | -15 to 15 | MACD and the last month |
| Stretch | -10 to 10 | RSI above 70 or below 30 |
| Price model | -20 to 20 | LightGBM's forecast for the next week |
| News | -15 to 15 | The tone of news and filings, without posts |
| Sudden move | -15 to 15 | The strongest one of the day |
| Unusual activity | -20 to 0 | The unusual activity score |
| Swings | -10 to 0 | A daily range far above what is usual for the share |

- "Why?" lists the parts that count most, with their points. A part without data is left out.
- The reader's profile (conservative, moderate or aggressive) decides how high a score must be for Buy or Accumulate, and how low for Sell or Reduce. When unusual activity reaches 60 out of 100, the action is Avoid.
- The parts that come from prices are tested on past years. News, sudden moves and unusual activity are not, because old news was not recorded.
- Beside a signal stands how often such signals were right in years the model had not seen, and how often the share went that way in any week.

## Choices

| Choice | Picked | Why |
|---|---|---|
| Price feed | One long-running worker process | A queue suits jobs that end, and the price stream runs all day. |
| Background jobs | Separate processes (`worker`, `news`) with asyncio loops | These jobs repeat all day, so a queue such as ARQ would add a part without helping. |
| Layout | One Python package, separate API and worker processes | Microservices would add work without helping a single developer. |
| Transformers | ONNX, int8, batched, cached by text hash | Runs on a laptop CPU. Shrinking a model can cost some accuracy, so the Data sources page shows how often each one is right. |
| Signals | A separate `signals` process: LightGBM trained each morning on ten years of daily prices, judged year by year on unseen years; SHAP values come from LightGBM itself | No separate SHAP or ARIMA packages. Studies for the backtest are kept in Redis. |
| Pattern models | Isolation Forest and a linear autoencoder (PCA), trained each morning on 40 days | PyTorch for an LSTM autoencoder is about 900 MB. On real data, windows these models call rare fall on days with 2.5 times the usual move or more. |
| Frontend | Next.js 15 | Version 16 is out. Moving to it can wait. |
| Python | 3.12 | Every package used here has a wheel for it. `tokenizers` stays below version 1, which is used differently. |

## Weak points

- **Few posts.** Without X or Reddit there may be no posts about a share, so alerts and signals work without them.
- **No proven edge.** In the app's own tests the price model did no better than always saying "up". The README has the numbers.
- **Short history of minute prices.** Yahoo gives them for a short time only, so the replay of the HCLTech fall uses hourly prices.
