import asyncio
from datetime import date, datetime, timedelta

import numpy as np
import pytest

from news2alert.bus import Bus
from news2alert.config import Settings
from news2alert.market.clock import IST
from news2alert.models import Bar, Quality
from news2alert.news.worker import run_news
from news2alert.providers.demo_pack import choose_pack, simulate
from news2alert.radar.replay import EVENTS, record_event, replay
from news2alert.radar.store import RadarStore
from news2alert.radar.worker import run_radar
from news2alert.storage import Storage
from news2alert.worker import run

EVENT_DAY = date(2025, 1, 14)


class Hourly:
    """Yahoo's hourly history in shape only: quiet weeks, then a fall of 8% on the event day."""

    async def get_history(self, symbol, interval, start, end):
        assert interval == "60m"
        rng = np.random.default_rng(len(symbol))
        bars, price, day = [], 1000.0, start.astimezone(IST).date()
        while day < end.astimezone(IST).date():
            if day.weekday() < 5:
                for hour in range(7):
                    opened = price
                    price *= 1 + rng.normal(0, 0.003)
                    crash = symbol == "HCLTECH" and day == EVENT_DAY
                    if crash and hour == 0:
                        price *= 0.92
                    ts = datetime(day.year, day.month, day.day, 9 + hour, 15, tzinfo=IST)
                    bars.append(
                        Bar(symbol=symbol, interval="60m", ts=ts, open=opened, high=max(opened, price), low=min(opened, price),
                            close=price, volume=500_000 if crash else 100_000, source="yfinance", quality=Quality.DELAYED)
                    )  # fmt: skip
            day += timedelta(days=1)
        return bars


async def test_a_real_event_can_be_recorded_and_raises_a_shock(tmp_path):
    path = await record_event(Hourly(), "HCLTECH", EVENT_DAY, tmp_path, symbols=["NIFTY 50", "HCLTECH", "TCS"], pause=0)
    pack = choose_pack(path.name.removesuffix(".json.gz"), tmp_path, [])
    assert pack.kind == "recorded"
    assert "14 Jan 2025" in pack.label and "hourly" in pack.label
    assert {b.ts.astimezone(IST).date() for b in pack.bars} == {EVENT_DAY}
    assert {b.quality for b in pack.bars} == {Quality.DEMO}
    shocks = replay(pack)
    assert [s.symbol for s in shocks] == ["HCLTECH"]
    assert shocks[0].severity in ("HIGH", "CRITICAL")
    # An hourly price is only known when the hour is over.
    assert shocks[0].started_at.astimezone(IST).strftime("%H:%M") == "10:15"
    assert shocks[0].causes and all(c.url for c in shocks[0].causes)


async def test_events_are_never_chosen_by_themselves(tmp_path):
    await record_event(Hourly(), "HCLTECH", EVENT_DAY, tmp_path, symbols=["NIFTY 50", "HCLTECH"], pause=0)
    assert choose_pack("auto", tmp_path, ["NIFTY 50", "HCLTECH"]).kind == "simulated"


async def test_a_day_without_data_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="no prices"):
        await record_event(Hourly(), "HCLTECH", date(2025, 1, 12), tmp_path, symbols=["NIFTY 50", "HCLTECH"], pause=0)
    assert list(tmp_path.iterdir()) == []


def test_built_in_events_have_sources():
    for event in EVENTS:
        assert event.headlines and all(h.url.startswith("https://") for h in event.headlines)


def test_the_simulated_day_holds_one_crash_that_says_it_is_simulated():
    pack = simulate(["NIFTY 50", "INFY", "TCS", "RELIANCE"])
    shocks = replay(pack)
    assert [s.symbol for s in shocks] == ["INFY"]
    assert shocks[0].severity in ("HIGH", "CRITICAL")
    assert all(h.title.startswith("Simulated: ") for h in pack.headlines)


async def test_whole_demo_rings_and_starts_clean_when_the_day_loops(database_url, redis_url, tmp_path):
    path = await record_event(Hourly(), "HCLTECH", EVENT_DAY, tmp_path, symbols=["NIFTY 50", "HCLTECH", "TCS"], pause=0)
    settings = Settings(
        _env_file=None, database_url=database_url, redis_url=redis_url, data_mode="demo", demo_speed=300,
        recorded_dir=str(tmp_path), demo_pack=path.name.removesuffix(".json.gz"), models_dir=str(tmp_path / "m"),
    )  # fmt: skip
    rung = []
    async with Storage.open(database_url, "demo") as storage, Bus.open(redis_url, "demo") as bus:

        async def listen():
            async for message in bus.subscribe_shocks():
                rung.extend(s for s in message.items if message.alert)

        jobs = [
            asyncio.create_task(j)
            for j in (listen(), run(settings), run_news(settings), run_radar(settings, None, every=0.05))
        ]
        try:
            async with asyncio.timeout(12):
                while len(rung) < 2:  # once in each loop of the day
                    await asyncio.sleep(0.05)
                    for job in jobs[1:]:
                        if job.done():
                            job.result()
        finally:
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
        assert {s.symbol for s in rung} == {"HCLTECH"}
        assert all(s.simulated for s in rung)
        assert len(await RadarStore(storage).recent()) <= 1
