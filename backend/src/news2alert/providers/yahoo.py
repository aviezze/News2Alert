"""Prices through yfinance. Unofficial and for personal use, so everything is labelled DELAYED.

Two feeds run together. Polling asks for one symbol at a time, inside an hourly request budget, and
brings minute bars and the previous close. Yahoo's push stream brings price changes in between.
"""

import asyncio
import math
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta

import pandas as pd
import structlog
import yfinance as yf
from pydantic import ValidationError
from yfinance.exceptions import YFRateLimitError

from ..market.clock import IST, Session, market_status, phases
from ..market.universe import yahoo_symbol
from ..models import Bar, Quality, Quote, Update
from .base import LONGEST_WAIT, RATE_LIMIT_WAIT, ProviderError, RateLimited

log = structlog.get_logger()

PUSH_URL = "wss://streamer.finance.yahoo.com/?version=2"
BATCH = 4
GIVE_UP_AFTER = 8
SLOWEST = 8.0  # seconds per request after refusals: one round of all shares then takes about seven minutes
CLOSED_MARKET_POLL = 900.0
PUSH_RETRY = 60.0
STEP = {
    "1m": timedelta(minutes=1),
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "1h": timedelta(hours=1),
    "1d": timedelta(days=1),
}

# Without this, yfinance logs failures and hands back empty tables.
yf.config.debug.hide_exceptions = False


def _number(value) -> float | None:
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) and value > 0 else None


def _volume(value) -> int | None:
    number = _number(value)
    return None if number is None else int(number)


def _time(value) -> datetime | None:
    if value is None or pd.isna(value):
        return None
    stamp = pd.Timestamp(value, unit="s", tz="UTC") if isinstance(value, int | float) else pd.Timestamp(value)
    return stamp.to_pydatetime()


def _ticker(symbol: str) -> yf.Ticker:
    ticker = yf.Ticker(yahoo_symbol(symbol))
    # Otherwise yfinance asks Yahoo for it. It keeps the answer in a file, but on a fresh server its first questions
    # get in each other's way making that file. Then it asks twice for every price for as long as we run.
    ticker._tz = str(IST)
    return ticker


class YahooProvider:
    name = "yfinance"
    quality = Quality.DELAYED
    stall_after = 180.0

    def __init__(
        self,
        requests_per_hour: int = 1500,
        push: bool = True,
        push_url: str = PUSH_URL,
        patient: bool = False,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self._gap = 3600 / requests_per_hour
        self._push = push
        self._push_url = push_url
        self._patient = patient  # history waits as long as Yahoo refuses
        self._now = now
        self._sleep = sleep
        self._last: dict[str, Quote] = {}
        self._failures = 0  # in a row
        self._refused = False

    async def stream(self, symbols: list[str]) -> AsyncIterator[Update]:
        queue: asyncio.Queue[Update | Exception] = asyncio.Queue(maxsize=1000)
        tasks = [asyncio.create_task(self._poll_forever(symbols, queue))]
        if self._push:
            tasks.append(asyncio.create_task(self._push_forever(symbols, queue)))
        try:
            while True:
                item = await queue.get()
                if isinstance(item, Exception):
                    raise item
                yield item
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    # Polling

    async def _poll_forever(self, symbols: list[str], queue: asyncio.Queue) -> None:
        try:
            # The first pass is quick, so the page fills up, but not right after Yahoo asked us to slow down.
            gap = self._gap if self._refused else 0.0
            symbols = sorted(symbols, key=self._last.__contains__)  # those without a price first
            while True:
                async for update in self._one_pass(symbols, gap):
                    await queue.put(update)
                gap = self._gap
                await self._wait_if_closed()
        except asyncio.CancelledError:
            raise
        except ProviderError as error:
            if isinstance(error, RateLimited):
                self._refused, self._gap = True, max(self._gap, min(2 * self._gap, SLOWEST))
            await queue.put(error)
        except Exception as error:
            log.exception("yahoo.poll_crashed")
            await queue.put(ProviderError(str(error)))

    async def snapshot(self, symbols: list[str]) -> Update:
        """One quick pass over the symbols."""
        total = Update()
        async for update in self._one_pass(symbols, 0):
            total.quotes.extend(update.quotes)
            total.bars.extend(update.bars)
        return total

    async def _one_pass(self, symbols: list[str], gap: float) -> AsyncIterator[Update]:
        for i in range(0, len(symbols), BATCH):
            batch = symbols[i : i + BATCH]
            if gap:
                await self._sleep(gap * len(batch))
            results = await asyncio.gather(*(asyncio.to_thread(self._fetch, s) for s in batch), return_exceptions=True)
            update = Update()
            for symbol, result in zip(batch, results, strict=True):
                if isinstance(result, YFRateLimitError):
                    raise RateLimited("Yahoo is limiting requests")
                if isinstance(result, Exception):
                    self._failures += 1
                    log.warning("yahoo.symbol_failed", symbol=symbol, error=str(result))
                    if self._failures >= min(GIVE_UP_AFTER, len(symbols)):
                        self._failures = 0
                        raise ProviderError(f"Yahoo is not answering: {result}")
                    continue
                self._failures = 0
                quote, bars = result
                self._last[symbol] = quote
                update.quotes.append(quote)
                update.bars.extend(bars)
            if update.quotes:
                yield update

    async def _wait_if_closed(self) -> None:
        now = self._now()
        status = market_status(now)
        if status.session in (Session.CLOSED, Session.POST_CLOSE):
            await self._sleep(min(CLOSED_MARKET_POLL, (status.next_change - now).total_seconds()))

    def _fetch(self, symbol: str) -> tuple[Quote, list[Bar]]:
        ticker = _ticker(symbol)
        frame = ticker.history(period="1d", interval="1m", auto_adjust=False, actions=False)
        meta = ticker.get_history_metadata()
        bars = self._bars(symbol, "1m", frame)
        now = self._now()

        event_time = _time(meta["regularMarketTime"] if "regularMarketTime" in meta else None)
        price = _number(meta["regularMarketPrice"] if "regularMarketPrice" in meta else None)
        if event_time is None or price is None:
            raise ProviderError("Yahoo sent no current price")
        field = lambda *names: next((v for n in names if n in meta and (v := _number(meta[n]))), None)  # noqa: E731
        quote = Quote(
            symbol=symbol,
            price=price,
            prev_close=field("previousClose", "chartPreviousClose"),
            open=bars[0].open if bars else None,
            high=field("regularMarketDayHigh") or max((b.high for b in bars), default=None),
            low=field("regularMarketDayLow") or min((b.low for b in bars), default=None),
            volume=_volume(field("regularMarketVolume")) or sum(b.volume or 0 for b in bars) or None,
            event_time=event_time,
            received_time=now,
            source=self.name,
            quality=self.quality,
            note=self._note(symbol, price, event_time, now, bars),
        )
        if market_status(now).is_open:
            bars = [b for b in bars if b.ts + STEP["1m"] <= event_time]
        return quote, bars

    @staticmethod
    def _note(symbol: str, price: float, event_time: datetime, now: datetime, bars: list[Bar]) -> str:
        """Yahoo adds the closing auction to the Sensex hours late. Until then it repeats the last trading minute."""
        ends = [
            end for session, _, end in phases(event_time.astimezone(IST).date()) if session is Session.CLOSING_AUCTION
        ]
        if symbol == "SENSEX" and ends and now >= ends[0] and bars and price == bars[-1].close:
            return "Closing auction not included yet"
        return ""

    def _bars(self, symbol: str, interval: str, frame: pd.DataFrame) -> list[Bar]:
        bars = []
        columns = ["Open", "High", "Low", "Close", "Volume"]
        for ts, open_, high, low, close, volume in frame[columns].itertuples(name=None) if len(frame) else ():
            try:
                bars.append(
                    Bar(
                        symbol=symbol,
                        interval=interval,
                        ts=ts.to_pydatetime(),
                        open=open_,
                        high=high,
                        low=low,
                        close=close,
                        volume=_volume(volume),
                        source=self.name,
                        quality=self.quality,
                    )
                )
            except ValidationError:
                continue  # Yahoo leaves blanks for minutes it has no data for. We leave the gap.
        return bars

    async def get_history(self, symbol: str, interval: str, start: datetime, end: datetime) -> list[Bar]:
        def fetch() -> pd.DataFrame:
            return _ticker(symbol).history(start=start, end=end, interval=interval, auto_adjust=False, actions=False)

        wait = RATE_LIMIT_WAIT
        while True:
            try:
                return self._bars(symbol, interval, await asyncio.to_thread(fetch))
            except YFRateLimitError as error:
                if not self._patient:
                    raise RateLimited("Yahoo is limiting requests") from error
            except Exception as error:
                raise ProviderError(str(error)) from error
            log.warning("yahoo.history_waits", symbol=symbol, seconds=wait)
            await self._sleep(wait)
            wait = min(2 * wait, LONGEST_WAIT)

    # Push

    async def _push_forever(self, symbols: list[str], queue: asyncio.Queue) -> None:
        names = {yahoo_symbol(s): s for s in symbols}

        async def handle(message: dict) -> None:
            quote = self._from_push(names, message)
            if quote:
                self._last[quote.symbol] = quote
                await queue.put(Update(quotes=[quote]))

        while True:
            socket = yf.AsyncWebSocket(url=self._push_url, verbose=False)
            try:
                await socket.subscribe(list(names))
                await socket.listen(handle)
            except Exception as error:
                log.warning("yahoo.push_down", error=str(error), retry_seconds=PUSH_RETRY)
            finally:
                await socket.close()
            await asyncio.sleep(PUSH_RETRY)

    def _from_push(self, names: dict[str, str], message: dict) -> Quote | None:
        symbol = names.get(message.get("id", ""))
        price = _number(message.get("price"))
        if symbol is None or price is None or "time" not in message:
            return None
        price = round(price, 2)  # sent as a 32-bit float
        event_time = datetime.fromtimestamp(int(message["time"]) / 1000, UTC)
        last = self._last.get(symbol)
        if last is None:
            return None  # wait for the first poll, which has the previous close
        if event_time.date() != last.event_time.astimezone(UTC).date():
            return None  # a new day starts with a poll, so yesterday's high and low are not carried over
        return last.model_copy(
            update={
                "price": price,
                "high": max(price, last.high or price),
                "low": min(price, last.low or price),
                "volume": _volume(message.get("day_volume")) or last.volume,
                "event_time": event_time,
                "received_time": self._now(),
            }
        )
