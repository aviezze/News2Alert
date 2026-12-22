# News2Alert

News alerts for 200 large and mid-sized companies on NSE and BSE: the Nifty 50, the Nifty Next 50 and the Nifty Midcap 100. It reads headlines, exchange filings, RBI and SEBI notices and public posts, works out which company each one is really about and how much it matters, and tells people on the site and on Telegram when something important comes out.

![The front page, with alerts from 22 December 2026](docs/front-page.png)

## Use it

Open **<https://news2alert.onrender.com>** and make an account with Google. There is nothing to install. An account works only after the email address is shown to be yours. You must be 18 or older.

If nobody has used the site for 15 minutes, it sleeps, and the first visit takes about a minute.

The owner sees more than everyone else:

| | Everyone who signs up | The owner |
|---|---|---|
| News, tone, news alerts, watchlist | Yes | Yes |
| Rumour tracker, calendar of results and dividends, morning and evening brief | Yes | Yes |
| Questions about a share, answered from the stored news with sources | 10 a day | 10 a day |
| Alerts and briefs on their own Telegram | Yes | Yes |
| Prices and charts | TradingView's, from the last trading days | The app's own, of today, for the Nifty 50. TradingView's for the others |
| Sudden moves, buy or sell signals, backtest, Lag Lab | No | Yes, for the Nifty 50 |

This is because of the rules. NSE's prices may not be shown to the public without a licence, and SEBI does not let educational sites use the prices of the last 30 days to suggest what a named share will do. A live buy or sell signal does that.

For educational/informational purposes only. Not investment advice. Not SEBI-registered.

## Two ways to run it

You only need this section if you want a copy of your own. Each way works without the other.

| | On Render | On your own computer |
|---|---|---|
| Works while your computer is off | Yes | No |
| Address for other people | Always the same | New at every start |
| News without a Gemini key | Judged by word lists | Judged by larger trained models |
| How to set it up | `GO-LIVE.md`, part 1 | Below |

Both use Docker. Render does that by itself, each time the code here changes.

### On your own computer

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/).

1. Double-click `start-news2alert.bat`. It starts everything, asks once for the Telegram bot's token, and opens the site.
2. Make your own account. **The first account owns the site**, and it can only be made on this computer.
3. Give the public address to anyone. The window and your Account page show it. It changes at every start and works while your computer is on. Other people can make an account once codes can be sent by email: fill in the `MAIL_` lines in `.env`, as `.env.example` shows.

On a Mac or Linux: `touch .env && docker compose --profile share up -d --build`, then open <http://localhost:3000>.

The first start downloads a few gigabytes. These helpers are for the copy on your computer:

| To do this | Run |
|---|---|
| Set or change the Telegram bot | `extras\setup-telegram.bat` |
| Turn the public address on or off | `extras\sharing.bat` |
| Set a new password, yours or somebody else's | `extras\new-password.bat` |
| Let Gemini read the news | Put a free key from [AI Studio](https://aistudio.google.com/apikey) behind `GEMINI_API_KEY=` in `.env` and start again |
| Watch the alerts catch a real crash (HCLTech, 14 Jan 2025) | `extras\watch-crash.bat`. Go back to live with `start-news2alert.bat` |
| Play the DEMO replay | `docker compose --env-file .env --env-file demo.env up --build` |
| Test the sources | `docker compose exec news news2alert check-news` and `docker compose run --rm worker news2alert check-yahoo` |
| Save today's real session for the DEMO | `docker compose run --rm worker news2alert record` (after 3:30 pm) |
| Remove everything, accounts included | `docker compose down -v` |

## The Telegram bot

One bot serves everyone. On the Account page a person chooses Connect Telegram and presses Start; from then on that chat gets that person's alerts and nobody else's. In the chat, `/add TCS`, `/list`, `/latest`, `/news INFY`, `/pause` and `/help` work too.

A bot can be used by one program at a time. If the Account page says that another program is using it, stop that program, or send `/revoke` to @BotFather and use the new token.

## What the words mean

- **Impact:** how much a story matters to the company, from 0 (nothing new) to 3 (major). Gemini gives it, and stories rated 2 or 3 are read a second time by another model. If the two disagree, the story counts as mixed.
- **News alert:** a story with impact 2 or 3, or far more stories than usual at that hour. While Gemini has not read a story, its wording decides (results far from what was expected, a senior person leaving, a SEBI order). An alert says nothing about where the share will go.
- **Reads good, reads bad, bullish, bearish, mixed:** what the text means for the company, as a model reads it.
- **Routine filing:** paperwork such as trading-window notices, employee shares and lost share certificates. It is hidden unless you ask for it, and it never raises an alert.
- **Unconfirmed:** a report from unnamed sources that the company has not answered at the exchange. The rumour tracker marks it confirmed, denied or answered when a filing comes.
- **Promotional wording:** the post uses phrases such as "sure shot". It is left out of the tone.

For the owner:

- **"Delayed prices as of 11:32":** the time of the price, not the time now. A price that is missing or more than 25 minutes old is hidden.
- **Sudden move:** a share whose price, trading or news is far from what is usual for it. The headlines beside it may or may not be the reason.
- **Unusual activity:** odd posting or trading patterns, 0 to 100. The app cannot tell the reason and does not claim one.
- **Signals:** a score from -100 to 100 for about a week ahead, with its reasons. Beside it is how often such signals were right in years the model had not seen.
- **Backtest:** what following the price part of the signals would have earned, after Indian delivery costs.
- **Yellow DEMO bar:** the prices are not live. Until you record a session they are random, and every stock starts at ₹1,000.

## Limits

- **The signals have no proven edge.** On 33 shares from 2019 to 2026 the price model got the next week's direction right 52.2% of the time. Always saying "up" was right 53.1% of the time. Following the signals earned more than holding on 6 of 33 shares.
- **Gemini can misread a story,** and how often it does has not been measured. Its answers are checked before they are shown: an answer to a question needs a source, its numbers have to stand in that source, and advice is removed.
- Gemini's free plan allows a limited number of requests a day, and Google does not publish the number. The site stops at 400, shared by everything, and on a busy day 200 companies can use them up. After that, word lists and fixed rules do the work until about 1:30 pm.
- Gemini's free plan may not be used for people in the EEA, Switzerland and the UK, so with a key the site is not offered there.
- **Prices and signals cover the Nifty 50 only.** Yahoo does not answer often enough for 200 shares, and the free server is too small.
- "More stories than usual" can only be told after four trading days, because before that there is nothing to compare with. This counts for a new copy, and here for the 150 companies that joined on 23 December 2026.
- A headline that says only "Tata Motors" is linked to neither of the two companies of that name, because it does not say which one is meant.
- Filings come from the NSE, not from the BSE.
- Rumours and filings are matched by rules on their wording. A match can be wrong, so each one links to both sides.
- The calendar holds only dates that companies have filed with the NSE while the site was running or in the 60 days before.
- Without email set up, a forgotten password can only be reset through Telegram or by the owner. On Render people sign in with Google and need no password.
- NSE asks readers to check its filings every 5 minutes, so a filing can arrive that much later.
- Business Standard's terms do not clearly allow another site to show its headlines. `GO-LIVE.md` says what to do.
- yfinance is unofficial, late, and for personal use. Its prices reach the owner alone.
- Alerts on sudden moves can come 15 to 20 minutes after the move. On 510 real trading days (33 shares) price and trading alone gave about 2 a day per 50 shares and caught 119 of 155 days on which a share closed 5% or more away. The limits were set while looking at those same days.
- News is part of live signals but not of the tests, because old news was not recorded. Only today's large companies are tested, which makes holding look better than it was.
- Foreign investor (FPI) figures come from NSDL's public daily page. Its terms for reuse are not stated, so only the owner sees them.
- The 2027 holidays are the expected ones, and the app says so. When NSE publishes its list, put it under `holidays` in `backend/src/news2alert/market/calendar.json`.
- Bluesky does not give follower counts in search results, so account age is used instead.
- Without Gemini, "Infosys rises, TCS falls" gives both companies the same tone.
- The tone models learned from US finance text. The Data sources page shows how often each is right, measured on your computer.
- The lists of companies are those of NSE Indices on 22 December 2026 and live in `market/instruments.csv`. They change twice a year, and `news/aliases.csv` holds the names that headlines use.
- Email and the setup on a server of your own have not been tried with real accounts yet.

## For development

- **All tests:** `make test`. The backend needs PostgreSQL and Redis on localhost; see `backend/tests/conftest.py`.
- **In a real browser:** start the DEMO with `docker compose --env-file demo.env up -d --build`. Then, in `frontend`, run `npx playwright install chromium` and `npx playwright test`.
- **Sign-in in a real browser:** start a fresh copy with `SIGN_IN=true docker compose --env-file demo.env -f docker-compose.yml -f frontend/e2e/mailbox.yml up -d --build`, which adds a stand-in mailbox, and run `PEOPLE=1 npx playwright test people`.

`docs/ARCHITECTURE.md` explains the design, and `docs/PROVIDERS.md` the data sources and their rules.

## Credits

The rumour tracker, the calendar, the questions, the briefs, the filter for routine filings and the reading by Gemini follow ideas from [tejasjainn](https://github.com/tejasjainn/bazaarpulse). Other ideas came from seven open projects: [KerolosAtef](https://github.com/KerolosAtef/Stock-market-prediction-using-sentiment-analysis-of-twitter), [AtharvaJaiswal005](https://github.com/AtharvaJaiswal005/Stock-Market-Manipulation-Detection-via-Tweet-Analysis), [alvarobartt](https://github.com/alvarobartt/twitter-stock-recommendation), [jonasrothfuss](https://github.com/jonasrothfuss/Investor-Sentiment-on-Twitter), [aysekonus](https://github.com/aysekonus/tweetSentimentAnalysis), [gregyjames](https://github.com/gregyjames/twitter-stock-sentiment) and [poojathakoor](https://github.com/poojathakoor/twitter-stock-sentiment). None of their code or data is in this repository.

Gemini is a service of Google. News2Alert is not connected with Google, NSE or SEBI.

The tone models are [FinBERT](https://huggingface.co/ProsusAI/finbert) by Prosus AI and [Twitter-RoBERTa](https://huggingface.co/cardiffnlp/twitter-roberta-base-sentiment-latest) by Cardiff NLP (CC BY 4.0). The charts for visitors come from [TradingView](https://www.tradingview.com).
