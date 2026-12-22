import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta

import numpy as np
import pytest
from conftest import OPEN_AT, make_bar, make_news, make_quote

from news2alert.bus import Bus
from news2alert.config import Settings
from news2alert.models import Bar, Quality, Update
from news2alert.news.store import NewsStore
from news2alert.providers.base import ProviderError
from news2alert.radar.store import RadarStore
from news2alert.radar.worker import run_radar
from news2alert.storage import Storage

DAYS = [OPEN_AT.replace(hour=9, minute=15) - timedelta(days=n) for n in range(90, 0, -1)]
DAYS = [d for d in DAYS if d.weekday() < 5]


class Past:
    """Stands in for Yahoo's history: quiet days of about 1%, 15,000 shares a quarter-hour."""

    def __init__(self, fail=()):
        self.asked, self.fail = [], set(fail)

    async def get_history(self, symbol, interval, start, end):
        self.asked.append((symbol, interval))
        if symbol in self.fail:
            raise ProviderError("no answer")
        rng = np.random.default_rng(abs(hash(symbol)) % 1000)
        bars, price = [], 100.0
        for day in DAYS:
            if not start <= day < end:
                continue
            if interval == "1d":
                price *= 1 + rng.normal(0, 0.01)
                bars.append(self._bar(symbol, "1d", day.replace(hour=0, minute=0), price, price, 375_000))
            else:
                for q in range(25):
                    opened, price = price, price * (1 + rng.normal(0, 0.002))
                    bars.append(self._bar(symbol, "15m", day + timedelta(minutes=15 * q), opened, price, 15_000))
        return bars

    @staticmethod
    def _bar(symbol, interval, ts, opened, close, volume):
        return Bar(symbol=symbol, interval=interval, ts=ts, open=opened, high=max(opened, close), low=min(opened, close),
                   close=close, volume=volume, source="t", quality=Quality.DELAYED)  # fmt: skip


@asynccontextmanager
async def radar(database_url, redis_url, now, past=None, **kw):
    s = Settings(_env_file=None, database_url=database_url, redis_url=redis_url, **kw)
    async with Storage.open(database_url, s.namespace) as storage, Bus.open(redis_url, s.namespace) as bus:
        clock = {"now": now}
        task = asyncio.create_task(
            run_radar(
                s, past or Past(), now=lambda: clock["now"], every=0.05, pause=0, symbols=["NIFTY 50", "TCS", "INFY"]
            )
        )
        try:
            yield storage, bus, RadarStore(storage), clock
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def trade(storage, bus, symbol, percents, prev_close=100.0, volume=1000):
    bars = [
        make_bar(symbol, minute=m, close=prev_close * (1 + p / 100)).model_copy(update={"volume": volume})
        for m, p in enumerate(percents)
    ]
    await storage.write(Update(bars=bars))
    last = bars[-1]
    await bus.publish(
        Update(quotes=[make_quote(symbol, price=last.close, minute=len(percents), prev_close=prev_close)])
    )


async def until(check, seconds=8):
    async with asyncio.timeout(seconds):
        while not (found := await check()):
            await asyncio.sleep(0.02)
        return found


async def test_a_crash_becomes_one_alert_with_its_headline(database_url, redis_url):
    now = OPEN_AT + timedelta(minutes=62)
    async with radar(database_url, redis_url, now) as (storage, bus, store, clock):
        heard = []

        async def listen():
            async for message in bus.subscribe_shocks():
                heard.append(message)

        listener = asyncio.create_task(listen())
        await asyncio.sleep(0.1)
        await NewsStore(storage).save([
            make_news("n", title="TCS profit misses estimates", published_at=OPEN_AT - timedelta(hours=2)),
        ])  # fmt: skip
        await trade(storage, bus, "NIFTY 50", [0.1] * 60)
        await trade(storage, bus, "INFY", [0.2] * 60)
        await trade(storage, bus, "TCS", [-0.2] * 42 + [-8.0] * 18, volume=4000)
        [shock] = await until(store.recent)
        assert (shock.symbol, shock.direction) == ("TCS", -1)
        assert shock.severity in ("HIGH", "CRITICAL")
        assert OPEN_AT + timedelta(minutes=42) < shock.started_at <= OPEN_AT + timedelta(minutes=46)
        assert [c.title for c in shock.causes] == ["TCS profit misses estimates"]
        assert any("Down 8.0%" in r for r in shock.reasons)
        await until(lambda: asyncio.sleep(0, heard))
        await asyncio.sleep(0.4)
        listener.cancel()
        assert len([m for m in heard if m.alert]) == 1  # said once, not on every pass


async def test_an_event_from_hours_ago_is_listed_but_does_not_ring(database_url, redis_url):
    now = OPEN_AT + timedelta(hours=9)
    async with radar(database_url, redis_url, now) as (storage, bus, store, clock):
        heard = []

        async def listen():
            async for message in bus.subscribe_shocks():
                heard.append(message)

        listener = asyncio.create_task(listen())
        await asyncio.sleep(0.1)
        await trade(storage, bus, "NIFTY 50", [0.1] * 375)
        await trade(storage, bus, "TCS", [-8.0] * 60 + [-7.5] * 315)
        await NewsStore(storage).save([
            make_news("soon", title="TCS falls after a client leaves", published_at=OPEN_AT + timedelta(hours=1)),
            make_news("evening", title="TCS profit misses estimates", published_at=OPEN_AT + timedelta(hours=8)),
        ])  # fmt: skip
        await asyncio.sleep(0.5)
        [shock] = await until(store.recent)
        assert "TCS profit misses estimates" not in [c.title for c in shock.causes]  # it came seven hours later
        await until(lambda: asyncio.sleep(0, heard))
        listener.cancel()
        assert not any(m.alert for m in heard)


async def test_an_ordinary_day_is_silent_and_the_status_says_what_was_learned(database_url, redis_url):
    async with radar(database_url, redis_url, OPEN_AT + timedelta(minutes=61)) as (storage, bus, store, _):
        for symbol in ("NIFTY 50", "TCS", "INFY"):
            await trade(storage, bus, symbol, [0.1] * 60)

        async def learned():
            status = await bus.radar_status()
            return status if status and status.past_days and status.activity else None

        status = await until(learned)
        assert status.followed == 3
        assert status.past_days >= 20
        assert status.past_alerts_per_day is not None
        assert {a.symbol for a in status.activity} == {"TCS", "INFY"}
        assert await store.recent() == []


async def test_history_is_fetched_once_and_kept(database_url, redis_url):
    first = Past()
    async with radar(database_url, redis_url, OPEN_AT, first) as (_, bus, _s, _c):
        await until(lambda: learned_all(bus))
    assert len(first.asked) == 6
    second = Past()
    async with radar(database_url, redis_url, OPEN_AT + timedelta(minutes=5), second) as (_, bus, _s, _c):
        await until(lambda: learned_all(bus))
    assert second.asked == []


async def learned_all(bus):
    status = await bus.radar_status()
    return status and status.learned == 3


async def test_a_share_without_history_is_skipped_not_guessed(database_url, redis_url):
    async with radar(database_url, redis_url, OPEN_AT + timedelta(minutes=61), Past(fail=["TCS"])) as (
        storage,
        bus,
        store,
        _,
    ):
        await trade(storage, bus, "NIFTY 50", [0.1] * 60)
        await trade(storage, bus, "TCS", [-9.0] * 60)
        await trade(storage, bus, "INFY", [-9.0] * 60)
        found = await until(store.recent)
        await asyncio.sleep(0.2)
        assert {s.symbol for s in found} == {"INFY"}


async def test_real_and_demo_alerts_are_apart(database_url, redis_url):
    async with radar(database_url, redis_url, OPEN_AT + timedelta(minutes=61)) as (storage, bus, store, _):
        await trade(storage, bus, "NIFTY 50", [0.1] * 60)
        await trade(storage, bus, "TCS", [-9.0] * 60)
        await until(store.recent)
    async with Storage.open(database_url, "demo") as demo:
        assert await RadarStore(demo).recent() == []


async def test_news_after_midnight_does_not_change_yesterdays_alerts(database_url, redis_url):
    async with radar(database_url, redis_url, OPEN_AT + timedelta(hours=16)) as (storage, bus, store, _):
        await NewsStore(storage).save([
            make_news("n", title="TCS CEO resigns in fraud probe", published_at=OPEN_AT + timedelta(hours=15, minutes=50)),
        ])  # fmt: skip
        await trade(storage, bus, "NIFTY 50", [0.1] * 375)
        await trade(storage, bus, "TCS", [0.1] * 375)
        await until(lambda: learned_all(bus))
        await asyncio.sleep(0.3)
        assert await store.recent() == []


@pytest.mark.parametrize("missing", ["bars", "prev_close"])
async def test_missing_prices_raise_nothing(database_url, redis_url, missing):
    async with radar(database_url, redis_url, OPEN_AT + timedelta(minutes=61)) as (storage, bus, store, _):
        await bus.publish(
            Update(quotes=[make_quote("TCS", 50, minute=60, prev_close=None if missing == "prev_close" else 100)])
        )
        await until(lambda: learned_all(bus))
        await asyncio.sleep(0.3)
        assert await store.recent() == []
