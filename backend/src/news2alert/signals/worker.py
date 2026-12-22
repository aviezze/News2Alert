"""Learns from ten years of daily prices each morning, then scores every share once a minute."""

import asyncio
import ctypes
import gc
import math
import sys
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import UTC, date, datetime, timedelta

import asyncpg
import numpy as np
import pandas as pd
import redis.exceptions
import structlog
from pydantic import BaseModel

from .. import turns
from ..bus import Bus
from ..config import Settings
from ..market.clock import IST
from ..market.universe import INDICES, tracked
from ..models import Bar, Quality, Quote, Update
from ..news.memory import news_store
from ..news.models import NewsItem
from ..news.tone import WINDOW, summarise
from ..providers.base import ProviderError
from ..providers.yahoo import YahooProvider
from ..radar.models import ActivityItem, Shock
from ..radar.shocks import RANK
from ..radar.store import RadarStore
from ..storage import Storage
from .engine import THRESHOLDS, USUAL, Scored, act, parts, price_points, score_share
from .forecast import FEATURES, Metrics, fit, leaning, table, walk_forward
from .indicators import ENOUGH, measure
from .models import Accuracy, Odds, SignalBoard, SignalStatus, Study
from .store import SignalStore, midnight
from .views import test

log = structlog.get_logger()

INDEX = "NIFTY 50"
YEARS = timedelta(days=3700)
RECENT = 400  # days needed to read today
CHART = 520  # days in the longest chart
CATCH_UP = timedelta(days=20)  # how far back prices are asked again when the kept lessons are from an earlier day
RECONNECT = 5
SOON = 15  # seconds between looks for new prices or lessons
COLUMNS = ["open", "high", "low", "close"]


def frame(rows: list[tuple], before: date) -> pd.DataFrame:
    kept = [r for r in rows if r[0] < before]
    return pd.DataFrame([r[1:] for r in kept], columns=COLUMNS, index=pd.DatetimeIndex([r[0] for r in kept]))


def with_today(past: pd.DataFrame, quote: Quote) -> pd.DataFrame:
    """The price now is treated as today's close."""
    day = pd.Timestamp(quote.event_time.astimezone(IST).date())
    if len(past) and day <= past.index[-1]:
        return past
    price = quote.price
    row = [quote.open or price, max(quote.high or price, price), min(quote.low or price, price), price]
    return pd.concat([past, pd.DataFrame([row], columns=COLUMNS, index=[day])])


def odds_of(rows: pd.DataFrame) -> dict[str, dict[str, Odds]]:
    """rows: score and later move of every share on every day the model had not seen."""
    found: dict[str, dict[str, Odds]] = {}
    if rows.empty:
        return found
    rose = float((rows["later"] > 0).mean())
    fell = float((rows["later"] < 0).mean())
    for profile in THRESHOLDS:
        actions = rows["score"].map(lambda s, p=profile: act(s, p))
        found[profile] = {}
        for action, up in (("BUY", True), ("ACCUMULATE", True), ("REDUCE", False), ("SELL", False)):
            later = rows.loc[actions == action, "later"]
            if len(later) >= 200:  # with fewer, the share that went right says little
                right = float(((later > 0) if up else (later < 0)).mean())
                found[profile][action] = Odds(right=right, cases=len(later), usual=rose if up else fell)
    return found


def give_back_memory() -> None:
    """Learning needs much for a minute. Without this, Linux keeps counting it as used."""
    gc.collect()
    if sys.platform == "linux":
        ctypes.CDLL(None).malloc_trim(0)


class Table(BaseModel):
    days: list[date]
    rows: list[list[float]]

    @classmethod
    def of(cls, bars: list[Bar], before: date) -> "Table":
        kept = {d: [b.open, b.high, b.low, b.close] for b in bars if (d := b.ts.astimezone(IST).date()) < before}
        return cls(days=list(kept), rows=list(kept.values()))

    def joined(self, newer: "Table") -> "Table | None":
        """With the days since. None when the two do not agree, as after a share split: older prices change then."""
        closes = {d: r[-1] for d, r in zip(self.days, self.rows, strict=True)}
        shared = [(closes[d], r[-1]) for d, r in zip(newer.days, newer.rows, strict=True) if d in closes]
        if not shared or any(abs(old / new - 1) > 0.005 for old, new in shared):
            return None
        first = sum(d < newer.days[0] for d in self.days)
        return Table(days=self.days[:first] + newer.days, rows=self.rows[:first] + newer.rows)

    def bars(self, symbol: str) -> list[Bar]:
        return [
            Bar(symbol=symbol, interval="1d", ts=midnight(day), volume=None, source=YahooProvider.name,
                quality=Quality.DELAYED, **dict(zip(COLUMNS, row, strict=True)))
            for day, row in zip(self.days, self.rows, strict=True)
        ]  # fmt: skip


class Lessons(BaseModel):
    model: str
    accuracy: Accuracy | None
    odds: dict[str, dict[str, Odds]]
    tested: int
    beat_holding: int
    past: dict[str, Table]
    studies: list[Study]


class Analyst:
    def __init__(self):
        self.past: dict[str, pd.DataFrame] = {}
        self.model = None
        self.accuracy: Accuracy | None = None
        self.odds: dict[str, dict[str, Odds]] = {}
        self.tested = self.beat_holding = 0

    def learn(self, past: dict[str, pd.DataFrame]) -> list[Study]:
        market = past[INDEX]["close"]
        shares = {s: d for s, d in past.items() if s != INDEX and len(d) >= ENOUGH}
        measures = {}
        for symbol, days in shares.items():
            turns.after_pages()
            measures[symbol] = measure(days, market)
        rows = table(measures, {s: d["close"] for s, d in shares.items()})
        rows["forecast"], metrics = walk_forward(rows)
        model = fit(rows)
        studies, judged = [], []
        for symbol, group in rows.groupby("symbol"):
            group = group.set_index("day")
            read = parts(group[FEATURES], group["forecast"])[group["forecast"].notna()]
            if read.empty:
                continue
            prices = shares[symbol].reindex(read.index)
            studies.append(
                Study(
                    symbol=symbol,
                    days=[d.date() for d in read.index],
                    opens=prices["open"].round(2).tolist(),
                    closes=prices["close"].round(2).tolist(),
                    parts={name: read[name].round(3).tolist() for name in read},
                )
            )
            judged.append(pd.DataFrame({"score": price_points(read).sum(axis=1), "later": group["later"]}).dropna())
        self.accuracy = Accuracy(**metrics._asdict()) if isinstance(metrics, Metrics) else None
        self.odds = odds_of(pd.concat(judged)) if judged else {}
        results = [test(s, 100, USUAL, "moderate") for s in studies]
        self.tested = len(results)
        self.beat_holding = sum(r.strategy_return > r.hold_return for r in results)
        self.past = {s: d.iloc[-RECENT:] for s, d in past.items()}
        self.model = model  # last: scoring runs beside this and starts once there is a model
        return studies

    def packed(self, studies: list[Study], past: dict[str, pd.DataFrame]) -> str:
        """Everything learned, as text, with the prices for the charts. The price model writes itself as text too."""
        model = getattr(self.model, "booster_", self.model)
        return Lessons(
            model=model.model_to_string(), accuracy=self.accuracy, odds=self.odds, tested=self.tested,
            beat_holding=self.beat_holding, studies=studies,
            past={
                s: Table(days=[d.date() for d in p.index[-CHART:]], rows=p[COLUMNS].iloc[-CHART:].round(4).to_numpy().tolist())
                for s, p in past.items()
            },
        ).model_dump_json()  # fmt: skip

    def remember(self, lessons: str | Lessons) -> Lessons:
        import lightgbm as lgb

        kept = Lessons.model_validate_json(lessons) if isinstance(lessons, str) else lessons
        self.accuracy, self.odds = kept.accuracy, kept.odds
        self.tested, self.beat_holding = kept.tested, kept.beat_holding
        self.past = {
            s: pd.DataFrame(t.rows[-RECENT:], columns=COLUMNS, index=pd.DatetimeIndex(t.days[-RECENT:]))
            for s, t in kept.past.items()
        }
        self.model = lgb.Booster(model_str=kept.model)
        return kept

    def score(
        self,
        quotes: dict[str, Quote],
        news: dict[str, list[NewsItem]],
        shocks: list[Shock],
        activity: dict[str, ActivityItem],
        now: datetime,
    ) -> list[Scored]:
        if self.model is None or INDEX not in quotes:
            return []
        market = with_today(self.past[INDEX], quotes[INDEX])["close"]
        found = []
        for symbol, past in self.past.items():
            quote = quotes.get(symbol)
            if symbol == INDEX or quote is None or len(past) < ENOUGH:
                continue
            turns.after_pages()
            f = measure(with_today(past, quote), market)
            last = f.iloc[[-1]]
            if not np.isfinite(last["ema200"].iloc[0]):
                continue
            expected = float(self.model.predict(last[FEATURES])[0])
            read = parts(f, pd.Series(expected, index=f.index))
            tone = summarise([n for n in news.get(symbol, []) if n.kind != "social"], now)
            day = quote.event_time.astimezone(IST).date()
            today = [s for s in shocks if s.symbol == symbol and s.started_at.astimezone(IST).date() == day]
            worst = max(today, key=lambda s: (RANK[s.severity], s.started_at), default=None)
            found.append(
                score_share(
                    symbol, quote.price, last.iloc[0], price_points(read).iloc[-1], expected,
                    leaning(self.model, last), tone.score, tone.items, worst, activity.get(symbol),
                )
            )  # fmt: skip
        return found


async def run_signals(
    settings: Settings,
    provider,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    every: float = 60,
    pause: float = 3,
    symbols: list[str] | None = None,
    sleep: Callable[[float], Awaitable] = asyncio.sleep,
) -> None:
    others = {i.symbol for i in INDICES} - {INDEX}
    symbols = symbols or [s for s in tracked() if s not in others]
    async with (
        Storage.open(settings.database_url.get_secret_value(), settings.namespace) as storage,
        Bus.open(settings.redis_url.get_secret_value(), settings.namespace) as bus,
        asyncio.TaskGroup() as group,
    ):
        store, news, radar = SignalStore(storage), news_store(storage), RadarStore(storage)
        analyst, learning, read = Analyst(), True, 0
        items: list[Scored] = []
        checked: datetime | None = None
        learned = asyncio.Event()

        async def report() -> None:
            shares = sum(len(d) >= ENOUGH for s, d in analyst.past.items() if s != INDEX)
            status = SignalStatus(
                followed=len(symbols) - 1, learned=shares or max(read - 1, 0), learning=learning,
                accuracy=analyst.accuracy, odds=analyst.odds, tested=analyst.tested, beat_holding=analyst.beat_holding,
                checked_at=checked,
            )  # fmt: skip
            await store.put_board(bus.client, SignalBoard(status=status, items=items), int(4 * max(every, 60)))

        async def remember(today: date) -> date | None:
            """After a restart: takes up the kept lessons, and the prices since. Returns the day they are from."""
            saved = await store.kept()
            if saved is None or today - saved[0] > CATCH_UP / 2:
                return None
            day, kept = saved[0], await asyncio.to_thread(Lessons.model_validate_json, saved[1])
            del saved
            for symbol in list(kept.past) if day != today else ():
                try:
                    bars = await provider.get_history(symbol, "1d", midnight(today) - CATCH_UP, midnight(today))
                    joined = kept.past[symbol].joined(Table.of(bars, today))
                except ProviderError as error:
                    log.warning("signals.no_history", symbol=symbol, error=str(error))
                    joined = None
                if joined is None:
                    del kept.past[symbol]
                else:
                    kept.past[symbol] = joined
            if INDEX not in kept.past:
                return None
            await asyncio.to_thread(analyst.remember, kept)
            learned.set()
            for found in kept.studies:
                await store.put_study(bus.client, found)
            for symbol, days in kept.past.items():
                await storage.write(Update(bars=days.bars(symbol)))
            log.info("signals.remembered", day=str(day), shares=len(kept.past) - 1)
            return day

        async def study() -> None:
            nonlocal learning, read
            learned_on: date | None = None
            while True:
                today = now().astimezone(IST).date()
                if settings.hosted and analyst.model is None:
                    learned_on = await remember(today)
                    learning = learned_on != today
                if today != learned_on:
                    past, read = {}, 0
                    for symbol in symbols:
                        try:
                            # All of it, every day: after a share split Yahoo changes the older prices too.
                            bars = await provider.get_history(symbol, "1d", midnight(today) - YEARS, midnight(today))
                            await storage.write(Update(bars=bars))
                        except ProviderError as error:
                            log.warning("signals.no_history", symbol=symbol, error=str(error))
                        past[symbol] = frame(await store.daily(symbol), today)
                        read += 1
                        await report()
                        await sleep(pause)
                    if len(past.get(INDEX, ())) >= ENOUGH and any(
                        len(d) >= ENOUGH for s, d in past.items() if s != INDEX
                    ):
                        studies = await asyncio.to_thread(analyst.learn, past)
                        for found in studies:
                            await store.put_study(bus.client, found)
                        if settings.hosted:
                            await store.keep(today, await asyncio.to_thread(analyst.packed, studies, past))
                        del studies
                        learned_on = today
                        if settings.hosted:
                            give_back_memory()
                        log.info("signals.learned", accuracy=analyst.accuracy and analyst.accuracy.model_dump())
                    learning = False
                    learned.set()
                # When Yahoo gives nothing, wait a while before asking for everything again.
                await asyncio.sleep(every if learned_on == today else 15 * every)

        async def watch() -> None:
            """Scores every `every` seconds, and at once when there are new lessons or prices of more shares."""
            nonlocal items, checked
            scored, priced = -math.inf, 0
            while True:
                moment, fresh = now(), learned.is_set()
                learned.clear()
                quotes = {q.symbol: q for q in await bus.latest()}
                due = fresh or len(quotes) > priced or time.monotonic() - scored >= every
                if analyst.model is not None and quotes and due:
                    scored, priced = time.monotonic(), len(quotes)
                    status = await bus.radar_status()
                    activity = {a.symbol: a for a in status.activity} if status else {}
                    by_symbol = await news.by_symbol(symbols, moment - WINDOW)
                    shocks = await radar.recent(since=moment - timedelta(days=5), limit=1000)
                    items = await asyncio.to_thread(analyst.score, quotes, by_symbol, shocks, activity, moment)
                    checked = moment
                    if items:
                        await store.save(quotes[INDEX].event_time.astimezone(IST).date(), items)
                await report()
                with suppress(TimeoutError):
                    await asyncio.wait_for(learned.wait(), min(every, SOON))

        group.create_task(study())
        group.create_task(watch())


async def run_signals_forever(settings: Settings) -> None:
    if settings.data_mode == "demo":
        log.info("signals.off", reason="signals use live data only")
        await asyncio.Event().wait()
    while True:
        try:
            await run_signals(settings, YahooProvider(push=False, patient=True), every=300 if settings.hosted else 60)
        except* (OSError, redis.exceptions.RedisError, asyncpg.PostgresError, asyncpg.InterfaceError) as group:
            log.warning("signals.reconnecting", error=str(group.exceptions[0]), retry_seconds=RECONNECT)
        await asyncio.sleep(RECONNECT)
