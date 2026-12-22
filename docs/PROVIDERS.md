# Data sources and their rules

Checked on 21 and 22 December 2026 by reading the pages linked here. This is a reading of public pages, not legal advice.

## Who may see what, and why

- **Live prices are for the owner alone.** [yfinance](https://raw.githubusercontent.com/ranaroussi/yfinance/main/README.md) is described by its own project as for personal use. NSE sells the right to show its data on a website, also for delayed and end-of-day data ([tariff, April 2026](https://nsearchives.nseindia.com/web/mediaattachment/2026-04/Download_End_of_the_Day_Data_Tariff_20260424120810.pdf)). Its [data policy](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/NSE_Data_Sharing%26Usage_Policy.pdf) counts historical data as market data too, and lets NSE consider lower fees or a waiver for students (clause 8.3).
- **Buy and sell signals are for the owner alone.** SEBI's circular of 8 May 2026 says that people engaged only in education must not use the prices of the [last 30 days](https://www.outlookmoney.com/invest/sebi-revises-norms-for-sharing-and-usage-of-price-data-for-educational-purposes) to suggest what a named share will do. A live signal does that, even with "educational" written on it. Registration as a Research Analyst is another matter: since December 2024 the [regulations](https://www.sebi.gov.in/sebi_data/attachdocs/oct-2026/1792127227860.pdf) define an analyst as someone who gives such calls "for consideration", which means any economic benefit. A free project without advertising seems to fall outside that.
- **Everyone else** gets news, tone, news alerts and TradingView's charts. TradingView's [free widgets](https://in.tradingview.com/widget/) may be put on any site and must keep their link. They show the Bombay exchange (`BSE:INFY`) with end-of-day data and refuse NSE symbols. On Tuesday 22 December at noon the charts and the Sensex ended on Monday, while the table of shares still showed Friday's close.
- **Business Standard's** terms do not mention headlines or feeds, and its feed page says only "all rights reserved". The terms forbid keeping copies of its content, apart from links and short snippets in search engines. The app keeps and shows the headline with a link. Ask before promoting the site, or hide the source from visitors with `VISITORS_HIDE`.

## Prices

Prices come from yfinance. It is free and unofficial, and its prices are always labelled DELAYED. Yahoo publishes no limits, and users report 429 errors.

On 22 December at 13:37 Yahoo refused the site on Render for two minutes. It had asked about 3,000 times an hour, twice as often as meant: yfinance asked for each share's time zone before every price, because its cache folder is new at each start and several first questions tried to make it together. The app now sets the time zone itself.

A broker's feed could be added later (`PriceProvider` in `docs/ARCHITECTURE.md`):

| Broker | Data cost | Good to know |
|---|---|---|
| Upstox | ₹0 | Free live feed, for private use only; its data may not be shown to users of any website. The [Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/) lasts one year, is read-only and cannot place orders. Storage, backtests and research are [allowed](https://upstox.com/developer/api-documentation/api-usage-policy) |
| FYERS | Listed as ₹0 | [Terms](https://fyers.in/terms-and-conditions-api/) describe private interfaces, or platforms whose users are all FYERS clients |
| Angel One SmartAPI | ₹0 | 50 symbols in one call, [one call a second](https://smartapi.angelone.in/smartapi/forum/user/admin/topics), and more frequent logins |
| Dhan | ₹499 + tax per 30 days | Paid data API |
| Zerodha Kite Connect | ₹500 a month per app | The free Personal plan has no live or historical data |

The prices in this table are from a [comparison](https://onetradejournal.com/trading-apis). Since 1 April 2026, orders through an API need a registered static IP and a fresh login each trading day. The app places no orders. Whether reading data needs a static IP too could not be confirmed for FYERS, Angel One, Dhan and Zerodha.

## News and posts

Only the headline, source, time and link are stored or shown.

| Source | Used | Good to know |
|---|---|---|
| Business Standard (markets, companies, results, economy) | Yes | Official RSS list |
| NSE board meetings and corporate actions | Yes | Official RSS, for the calendar. Each entry gives its date. The feeds hold the current day only |
| NSE announcements | Yes | Official RSS. It asks readers to check every 5 minutes, so a filing can show up to 5 minutes after NSE lists it. Some links in it are broken; the app then shows the filing without a link |
| RBI press releases, SEBI | Yes | Official RSS. SEBI asks for one check an hour. Recovery notices are left out |
| Bluesky | Yes | Its [search](https://docs.bsky.app/docs/api/app-bsky-feed-search-posts) is open without an account ([limits](https://docs.bsky.app/docs/advanced-guides/rate-limits)). People who hide their posts from logged-out viewers are left out. Post text is erased after 24 hours; only the score stays. How many posts mention NSE shares has not been measured |
| Google News | No | Its robots.txt disallows the search feeds |
| Economic Times, LiveMint, Moneycontrol | No | Feeds exist, but their terms could not be checked. `EXTRA_FEEDS` in `.env` adds them if you decide their terms allow it |
| Reddit | No | It stopped taking new API requests on 31 October 2026 ([TechCrunch](https://techcrunch.com/?p=3172243)), ended RSS on 13 November and shuts public access in [March 2027](https://ppc.land/reddit-to-halt-public-data-api-access-in-march-2027-as-14-000-apps-register/) |
| X | No | [$0.005 for each post read](https://docs.x.com/x-api/getting-started/pricing) and $0.010 for each user, paid in advance. Its [rules](https://docs.x.com/developer-guidelines) require removed posts to be deleted within 24 hours and forbid training models on posts |

## Gemini

Google's Gemini reads headlines and filings, answers questions about a share and writes the few sentences above a brief.

- **What is sent:** the headline, the kind of source and the names of the shares. For a question, also the question itself and the stored headlines, rumours and dates. Never an account, an email address, a watchlist, a post by a person or a price.
- **What Google does with it:** on the free plan it may use what is sent to improve its products, and people may read it ([terms](https://ai.google.dev/gemini-api/terms)). That is why the page asks readers to write nothing private.
- **Who may use it:** people of 18 or older. An app for people in the EEA, Switzerland or the UK needs the paid plan, so the site is not offered there while a key is set.
- **Limits:** Google shows the limits of the free plan only in AI Studio. Two people who looked at theirs in autumn 2026 saw 15 requests a minute and 500 a day for the Flash-Lite models ([source](https://www.aifreeapi.com/en/posts/google-gemini-api-free-tier)). The app stops at 10 and 400. Going over costs nothing without a billing account; Google only refuses.
- **Models:** `gemini-3.5-flash-lite`, and `gemini-3.1-flash-lite` for second opinions and when the first is busy.
- **Google's own page on [structured output](https://ai.google.dev/gemini-api/docs/structured-output)** describes a field that the server refused on 22 December 2026. The app uses `responseMimeType` and `responseSchema`, which it accepted.

## Tone models

These judge the news when there is no Gemini key, when Gemini does not answer, and always for posts.

| Model | Size | Judges |
|---|---|---|
| [Xenova/finbert](https://huggingface.co/Xenova/finbert) (ProsusAI FinBERT, int8) | 111 MB | News and filings |
| [Xenova/twitter-roberta-base-sentiment-latest](https://huggingface.co/Xenova/twitter-roberta-base-sentiment-latest) (cardiffnlp, int8) | 128 MB | Posts |
| Small TF-IDF model, trained on [Twitter Financial News](https://huggingface.co/datasets/zeroshot/twitter-financial-news-sentiment) (MIT) | 1 MB | Everything, until the two above are ready |

The two converted repositories state no licence of their own. The originals: Twitter-RoBERTa is CC BY 4.0, and the Privacy page names it. FinBERT's code is Apache 2.0, but its weights state no licence.

## NSE's trading hours (IST)

| Session | From 7 Dec 2026 | 3 Aug to 4 Dec 2026 |
|---|---|---|
| Continuous trading, stocks in the auction | to 15:30 | to 15:15 |
| Continuous trading, other stocks | to 15:30 | to 15:30 |
| Closing auction | 15:30 to 15:40 | 15:15 to 15:35 |
| Stock and index F&O | to 15:45 | to 15:40 |

- The auction covers stocks that have F&O contracts. Expiring index contracts stop at 15:30 on expiry day.
- Pre-open is 09:00 to 09:15 and trading starts at 09:15. Post-close is 15:50 to 16:00 ([Upstox](https://upstox.com/news/market-news/trading/nse-revises-closing-auction-market-timings-from-december-7-key-changes-traders-need-to-know/article-204585/)).
- The official close comes from the auction, so it can differ from the last traded price. The app looks sessions up by date, because the hours changed twice in 2026 ([Zerodha](https://zerodha.com/z-connect/updates/changes-to-closing-auction-session-cas-from-december-7-2026), [NSE](https://www.nseindia.com/static/products-services/closing-auction-session)).
