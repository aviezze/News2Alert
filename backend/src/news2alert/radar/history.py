"""Each share's own past: fetched once, kept in the database, topped up each day."""

import asyncio
import math
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta
from typing import NamedTuple, Protocol

import numpy as np
import structlog

from .. import turns
from ..market.clock import IST, phases
from ..models import Bar, Update
from ..providers.base import ProviderError
from ..storage import Storage
from .price import SLOT, SLOTS, Day, Usual, learn, read
from .shocks import assess, episodes

log = structlog.get_logger()

DAILY = timedelta(days=130)
QUARTERS = timedelta(days=58)  # Yahoo keeps 60 days of quarter-hours
LOOK_BACK = 40  # days used to learn what is usual within a day


class Provider(Protocol):
    async def get_history(self, symbol: str, interval: str, start: datetime, end: datetime) -> list[Bar]: ...


class Past(NamedTuple):
    """days x 25 quarter-hours, oldest first."""

    closes: np.ndarray
    days: list[date]
    moves: np.ndarray
    volumes: np.ndarray
    ends: np.ndarray  # price at the end of each quarter-hour


def previous_trading_day(day: date) -> date:
    while True:
        day -= timedelta(days=1)
        if phases(day):
            return day


def shape(daily: list[tuple], quarters: list[tuple], before: date) -> Past:
    """daily, quarters: rows of (start, open, close, volume)."""
    closes = np.array([close for ts, _, close, _ in daily if ts.astimezone(IST).date() < before])
    by_day: dict[date, dict[int, tuple]] = {}
    for ts, opened, close, volume in quarters:
        local = ts.astimezone(IST)
        slot = (local.hour * 60 + local.minute - 555) // SLOT
        if local.date() < before and 0 <= slot < SLOTS:
            by_day.setdefault(local.date(), {})[slot] = (100 * (close / opened - 1), volume, close)
    days = sorted(day for day, slots in by_day.items() if len(slots) >= SLOTS - 5)
    table = np.full((3, len(days), SLOTS), np.nan)
    for row, day in enumerate(days):
        for slot, values in by_day[day].items():
            table[:, row, slot] = [np.nan if v is None else v for v in values]
    return Past(closes, days, *table)


def usual_of(past: Past) -> Usual | None:
    return learn(past.closes, past.moves[-LOOK_BACK:], past.volumes[-LOOK_BACK:])


class History:
    def __init__(
        self,
        provider: Provider | None,
        storage: Storage,
        pause: float,
        sleep: Callable[[float], Awaitable] = asyncio.sleep,
    ):
        self._provider, self._storage, self._pause, self._sleep = provider, storage, pause, sleep
        self._tried: dict[str, date] = {}

    async def of(self, symbol: str, today: date) -> Past:
        """What is known about the days before `today`. Asks the provider at most once a day per share."""
        until = datetime.combine(today, datetime.min.time(), IST)
        past = await self.stored(symbol, today)
        newest = previous_trading_day(today)
        complete = past.days and past.days[-1] >= newest and usual_of(past) is not None
        if complete or self._provider is None or self._tried.get(symbol) == today:
            return past
        self._tried[symbol] = today
        for interval, span in (("1d", DAILY), ("15m", QUARTERS)):
            try:
                bars = await self._provider.get_history(symbol, interval, until - span, until)
                await self._storage.write(Update(bars=bars))
            except ProviderError as error:
                log.warning("radar.no_history", symbol=symbol, interval=interval, error=str(error))
            await self._sleep(self._pause)
        return await self.stored(symbol, today)

    async def keep(self, today: date) -> None:
        """For the next start, if the provider was asked today."""
        if today in self._tried.values():
            await self._storage.keep(today, datetime.combine(today, datetime.min.time(), IST) - DAILY)

    async def stored(self, symbol: str, today: date) -> Past:
        until = datetime.combine(today, datetime.min.time(), IST)
        daily = await self._storage.bar_rows(symbol, "1d", until - DAILY, until)
        quarters = await self._storage.bar_rows(symbol, "15m", until - QUARTERS, until)
        return shape(daily, quarters, until.date())


def as_day(past: Past, row: int, market: np.ndarray | None) -> Day | None:
    """A past day as minute prices. Each quarter-hour's price is used only from its end on."""
    if row == 0 or not math.isfinite(before := float(past.ends[row - 1][np.isfinite(past.ends[row - 1])][-1])):
        return None
    prices = np.full(SLOTS * SLOT, np.nan)
    prices[SLOT - 1 :: SLOT] = past.ends[row]
    volumes = np.repeat(np.nan_to_num(past.volumes[row]) / SLOT, SLOT)
    return Day(before, _carried(prices), volumes if np.isfinite(past.volumes[row]).any() else None, market)


def _carried(values: np.ndarray) -> np.ndarray:
    """Each gap takes the last known value. Before the first one it stays unknown."""
    known = np.where(np.isfinite(values), np.arange(len(values)), -1)
    last = np.maximum.accumulate(known)
    return np.where(last >= 0, values[np.maximum(last, 0)], np.nan)


def past_alerts(pasts: dict[str, Past], usuals: dict[str, Usual], index: str) -> tuple[int, float] | None:
    """How often these rules would have raised an alert on the stored days, from price and volume alone."""
    if index not in pasts or len(pasts[index].days) < 2:
        return None
    market: dict[date, np.ndarray] = {}
    for row, day in enumerate(pasts[index].days):
        if found := as_day(pasts[index], row, None):
            market[day] = 100 * (found.prices / found.prev_close - 1)
    alerts, days = 0, set()
    for symbol, usual in usuals.items():
        if symbol == index:
            continue
        turns.after_pages()
        for row, day in enumerate(pasts[symbol].days):
            whole = as_day(pasts[symbol], row, market.get(day)) if day in market else None
            if whole is None or abs(whole.prices[SLOT - 1] / whole.prev_close - 1) > 0.25:  # a share split
                continue
            days.add(day)
            steps = []
            for minute in range(SLOT, SLOTS * SLOT + 1, SLOT):
                part = Day(
                    whole.prev_close,
                    whole.prices[:minute],
                    None if whole.volumes is None else whole.volumes[:minute],
                    whole.market,
                )
                at = datetime.combine(day, datetime.min.time(), IST) + timedelta(minutes=555 + minute)
                steps.append((at, assess(read(part, usual), [])))
            alerts += len(episodes(steps))
    return (len(days), alerts / len(days)) if days else None
