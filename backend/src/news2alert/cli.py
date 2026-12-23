"""The news2alert command. COMMANDS below lists what it can do."""

import argparse
import asyncio
import getpass
import logging
import sys
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import structlog
import uvicorn

from .bus import Bus
from .config import Settings
from .desk.accounts import OWNER, Accounts
from .desk.bot import run_bot_forever
from .desk.site import Site
from .market.clock import IST, market_status
from .market.universe import priced
from .models import Quality
from .news.bluesky import SEARCH, parse_posts
from .news.feeds import SOURCES, FeedSpec, extra_feeds, parse_feed
from .news.models import NewsStatus
from .news.worker import AGENT, run_news_forever
from .providers.base import ProviderError
from .providers.demo_pack import Pack, load, save
from .providers.yahoo import YahooProvider
from .radar.replay import EVENTS, record_event, replay
from .radar.worker import run_radar_forever
from .signals.worker import run_signals_forever
from .storage import Storage
from .worker import run_forever

COMMANDS = (
    "api",
    "worker",
    "news",
    "radar",
    "signals",
    "bot",
    "check-yahoo",
    "check-close",
    "check-news",
    "check-shocks",
    "wait-models",
    "check-bot",
    "public-address",
    "make-owner",
    "new-password",
    "record",
)
FULL_ENOUGH = 200  # minutes; a normal day has 375


async def check_yahoo(provider) -> bool:
    try:
        update = await provider.snapshot(["NIFTY 50", "RELIANCE", "TCS"])
    except ProviderError as error:
        print(f"yfinance does not work from this computer right now.\nReason: {error}")
        return False
    for q in update.quotes:
        bars = sum(b.symbol == q.symbol for b in update.bars)
        change = "n/a" if q.change_pct is None else f"{q.change_pct:+.2f}%"
        at = f"{q.event_time.astimezone(IST):%d %b %H:%M}"
        print(f"{q.symbol:<10} {q.price:>12,.2f} {change:>8}  at {at}  {bars} minute bars")
    print("yfinance works. Prices are delayed and for personal use only.")
    return True


async def check_close(provider, now: datetime) -> None:
    """Yahoo gives a closing price in three places. They can differ after the closing auction."""
    symbols = ["SENSEX", "NIFTY 50", "RELIANCE"]
    try:
        update = await provider.snapshot(symbols)
        for symbol in symbols:
            quote = next(q for q in update.quotes if q.symbol == symbol)
            minute = max((b for b in update.bars if b.symbol == symbol), key=lambda b: b.ts)
            print(
                f"{symbol}\n  latest price  {quote.price:>12,.2f}  at {quote.event_time.astimezone(IST):%d %b %H:%M:%S}"
            )
            print(f"  last minute   {minute.close:>12,.2f}  at {minute.ts.astimezone(IST):%d %b %H:%M}")
            for bar in (await provider.get_history(symbol, "1d", now - timedelta(days=7), now + timedelta(days=1)))[
                -3:
            ]:
                print(f"  daily bar     {bar.close:>12,.2f}  for {bar.ts.astimezone(IST):%d %b}")
    except (ProviderError, StopIteration, ValueError) as error:
        print(f"Could not compare closing prices: {error or 'a price is missing'}")


async def check_news(feeds: list[FeedSpec], posts_url: str = SEARCH) -> int:
    """Reads every source once. Returns how many work."""
    working = 0
    now = datetime.now(UTC)
    async with httpx.AsyncClient(headers={"User-Agent": AGENT}, timeout=25, follow_redirects=True) as client:
        for name, url in [*((f.label + " " + f.name, f) for f in feeds), ("Bluesky", None)]:
            try:
                if url is None:
                    answer = await client.get(posts_url, params={"q": "sensex", "limit": 25, "sort": "latest"})
                else:
                    answer = await client.get(url.url)
                if answer.status_code != 200:
                    raise ValueError(f"error {answer.status_code}")
                items = parse_posts(answer.json(), now) if url is None else parse_feed(answer.content, url, now)
            except (httpx.HTTPError, ValueError) as error:
                print(f"FAILED  {name}: {error or type(error).__name__}")
                continue
            working += 1
            newest = max(items, key=lambda i: i.published_at, default=None)
            about = f"newest {newest.published_at.astimezone(IST):%d %b %H:%M}  {newest.title[:90]}" if newest else ""
            print(f"works   {name}: {len(items)} usable items, {len(answer.content) // 1000} KB. {about}")
    return working


async def check_shocks(provider, folder: Path, events=EVENTS, pause: float = 1) -> int:
    """Records known results-day falls from Yahoo's hourly history and replays them. Returns how many raised an alert."""
    raised = 0
    for event in events:
        path = folder / f"event-{event.symbol}-{event.date.isoformat()}.json.gz"
        if not path.exists():
            print(
                f"Getting hourly prices for {event.symbol} on {event.date:%d %b %Y}. This takes about two minutes.",
                flush=True,
            )
            try:
                path = await record_event(provider, event.symbol, event.date, folder, pause=pause)
            except SystemExit as problem:
                print(problem)
                continue
        found = replay(load(path))
        own = [s for s in found if s.symbol == event.symbol]
        raised += bool(own)
        print(f"{event.symbol} {event.date:%d %b %Y}: " + ("SHOCK" if own else "no alert"))
        for s in own:
            print(
                f"  {s.severity}, score {s.score:.0f}, first seen {s.started_at.astimezone(IST):%H:%M}, move {s.move:+.1f}%"
            )
            for reason in s.reasons:
                print(f"    {reason}")
        print(
            f"  Other shares with an alert that day: {', '.join(sorted({s.symbol for s in found} - {event.symbol})) or 'none'}"
        )
    return raised


async def wait_models(ask: Callable[[], Awaitable[NewsStatus | None]], pause: float = 5) -> bool:
    """Prints download progress until every model is ready and measured. Safe to close at any time."""
    said = ""
    while True:
        status = await ask()
        models = status.models if status else []
        line = "; ".join(
            f"{m.label}: {f'{m.progress:.0%} ' if m.progress is not None else ''}{m.detail or m.state}" for m in models
        )
        if line != said:
            print(line or "Waiting for the news service", flush=True)
            said = line
        measured = {a.model for a in status.accuracy} if status else set()
        if models and all(m.state in ("ready", "off") for m in models):
            if all(m.name in measured for m in models if m.state == "ready"):
                break
        await asyncio.sleep(pause)
    for a in status.accuracy:
        print(f"{a.model:<16} right {a.accuracy:.0%} (F1 {a.macro_f1:.2f}) on {a.items} items of {a.test_set}")
    return all(m.state == "ready" for m in models)


async def _wait_models(settings: Settings) -> bool:
    async with Bus.open(settings.redis_url.get_secret_value(), settings.namespace) as bus:
        return await wait_models(bus.news_status)


async def record(provider, folder: Path, now: datetime) -> Path:
    if market_status(now).is_open:
        raise SystemExit("Record after the market closes, so the file holds a whole day.")
    try:
        update = await provider.snapshot(priced())
    except ProviderError as error:
        raise SystemExit(f"Could not record: {error}") from error
    day = max((b.ts.astimezone(IST).date() for b in update.bars), default=None)
    bars = [b for b in update.bars if b.ts.astimezone(IST).date() == day]
    minutes = len({b.ts for b in bars})
    if minutes < FULL_ENOUGH:
        raise SystemExit(f"Could not record: only {minutes} minute(s) of data came back.")
    symbols = {b.symbol for b in bars}
    pack = Pack(
        kind="recorded",
        label=f"Recorded prices from {day:%d %b %Y}",
        prev_close={q.symbol: q.prev_close for q in update.quotes if q.prev_close and q.symbol in symbols},
        bars=[b.model_copy(update={"source": "recorded", "quality": Quality.DEMO}) for b in bars],
    )
    return save(pack, folder / f"{day.isoformat()}.json.gz")


def _ask_password() -> str | None:
    """What is typed does not show on the screen."""
    first = getpass.getpass("New password, at least 10 characters: ")
    if len(first) < 10:
        print("That is too short.")
        return None
    if getpass.getpass("The same password again: ") != first:
        print("Those two were not the same.")
        return None
    return first


async def _make_owner(settings: Settings) -> int:
    """For a server, where the first account cannot be made through the site."""
    async with Storage.open(settings.database_url.get_secret_value(), settings.namespace) as storage:
        accounts = Accounts(storage)
        if email := await accounts.email_of(OWNER):
            print(f"The owner is already {email}.")
            return 0
        email = (await asyncio.to_thread(input, "Your email: ")).strip().lower()
        if "@" not in email:
            print("That is not an email address.")
            return 1
        password = _ask_password()
        if password is None or await accounts.create_owner(email, password) is None:
            return 1
    print("Your account is ready. You own this site.")
    return 0


async def _new_password(settings: Settings) -> int:
    async with Storage.open(settings.database_url.get_secret_value(), settings.namespace) as storage:
        accounts = Accounts(storage)
        owner = await accounts.email_of(OWNER)
        if owner is None:
            print("There is no account yet. Open the site to make one.")
            return 1
        asked = await asyncio.to_thread(input, f"Whose password? Press Enter for the owner, {owner}: ")
        email = asked.strip().lower() or owner
        account = await accounts.by_email(email)
        if account is None:
            print("Nobody here has that email.")
            return 1
        password = _ask_password()
        if password is None:
            return 1
        await accounts.set_password(account, password)
    print(f"Done. Sign in as {email} with the new password.")
    return 0


async def _public_address(settings: Settings, patience: float = 45, pause: float = 1) -> None:
    """The tunnel needs some seconds to get its address."""
    until = time.monotonic() + patience
    while True:
        address = await Site(settings.site_address, settings.tunnel_status).address()
        if address or time.monotonic() > until:
            break
        await asyncio.sleep(pause)
    if address:
        print(f"  Everyone else:          {address}")
    else:
        print("  Everyone else:          no public address right now. extras\\sharing.bat turns it on.")


async def _check_bot(settings: Settings) -> int:
    token = settings.telegram_bot_token.get_secret_value()
    if not token:
        print("No Telegram bot is set up yet. extras\\setup-telegram.bat sets one up.")
        return 0
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            answer = (await client.get(f"{settings.telegram_api}/bot{token}/getMe")).json()
    except (httpx.HTTPError, ValueError):
        print("Telegram could not be reached.")
        return 1
    if not answer.get("ok"):
        print("Telegram does not know that token. Copy it again from BotFather.")
        return 1
    print(f"The bot @{answer['result']['username']} works.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="news2alert")
    parser.add_argument(
        "command",
        choices=COMMANDS,
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.format_exc_info,
            structlog.dev.ConsoleRenderer() if sys.stderr.isatty() else structlog.processors.JSONRenderer(),
        ]
    )
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)  # its failures are already reported by the adapter

    settings = Settings()
    if args.command == "api":
        from .api import WS_MAX_SIZE

        uvicorn.run(
            "news2alert.api:create_app",
            factory=True,
            host=args.host,
            port=args.port,
            log_level="warning",
            ws_max_size=WS_MAX_SIZE,
        )
    elif args.command in ("worker", "news", "radar", "signals", "bot"):
        job = {
            "worker": run_forever,
            "news": run_news_forever,
            "radar": run_radar_forever,
            "signals": run_signals_forever,
            "bot": run_bot_forever,
        }[args.command]
        try:
            asyncio.run(job(settings))
        except KeyboardInterrupt:
            pass
    elif args.command == "check-yahoo":
        sys.exit(0 if asyncio.run(check_yahoo(YahooProvider(push=False))) else 1)
    elif args.command == "check-close":
        asyncio.run(check_close(YahooProvider(push=False), datetime.now(UTC)))
    elif args.command == "check-news":
        sys.exit(0 if asyncio.run(check_news([*SOURCES, *extra_feeds(settings.extra_feeds)])) else 1)
    elif args.command == "check-shocks":
        asyncio.run(check_shocks(YahooProvider(push=False), Path(settings.recorded_dir)))
    elif args.command == "make-owner":
        sys.exit(asyncio.run(_make_owner(settings)))
    elif args.command == "new-password":
        sys.exit(asyncio.run(_new_password(settings)))
    elif args.command == "public-address":
        asyncio.run(_public_address(settings))
    elif args.command == "check-bot":
        sys.exit(asyncio.run(_check_bot(settings)))
    elif args.command == "wait-models":
        asyncio.run(_wait_models(settings))
    else:
        path = asyncio.run(record(YahooProvider(push=False), Path(settings.recorded_dir), datetime.now(UTC)))
        print(f"Saved {path}. DEMO mode will replay it from now on.")
