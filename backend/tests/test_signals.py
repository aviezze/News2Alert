import asyncio
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from conftest import OPEN_AT, make_quote
from test_api import running
from test_radar_api import shock

from news2alert.bus import Bus
from news2alert.config import Settings
from news2alert.market.clock import IST
from news2alert.models import Bar, Quality, Update
from news2alert.radar.models import ActivityItem
from news2alert.signals import backtest, views, worker
from news2alert.signals.engine import Scored, Weights, act, parts, price_points, score_share
from news2alert.signals.forecast import table, walk_forward
from news2alert.signals.indicators import measure
from news2alert.signals.models import SignalBoard, SignalStatus, Study
from news2alert.signals.store import SignalStore
from news2alert.signals.worker import Analyst, Table, odds_of, run_signals


def prices(seed=1, days=1300, drift=0.0003, end="2026-12-18") -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(drift, 0.015, days)))
    start = close * (1 + rng.normal(0, 0.004, days))
    top, low = np.maximum(start, close) * 1.004, np.minimum(start, close) * 0.996
    return pd.DataFrame(
        {"open": start, "high": top, "low": low, "close": close}, index=pd.bdate_range(end=end, periods=days)
    )


def test_a_measure_never_uses_later_prices():
    day, market = prices(), prices(2)["close"]
    whole, cut = measure(day, market), measure(day.iloc[:900], market.iloc[:900])
    pd.testing.assert_frame_equal(whole.iloc[:900], cut)


def test_each_year_is_forecast_from_earlier_years_only():
    shares = {f"S{i}": prices(i) for i in range(4)}
    market = prices(9)["close"]
    closes = {s: d["close"] for s, d in shares.items()}
    rows = table({s: measure(d, market) for s, d in shares.items()}, closes)
    said, metrics = walk_forward(rows)
    assert metrics.first_year == rows["day"].dt.year.min() + 3
    assert said[rows["day"].dt.year < metrics.first_year].isna().all()
    # Changing what happens in the last year must not change what was said about it.
    changed = rows.copy()
    changed.loc[rows["day"].dt.year == metrics.last_year, "later"] *= -50
    pd.testing.assert_series_equal(walk_forward(changed)[0], said)


def test_the_risk_profile_moves_the_limits_and_unusual_activity_means_avoid():
    assert [act(30, p) for p in ("conservative", "moderate", "aggressive")] == ["HOLD", "ACCUMULATE", "BUY"]
    assert (act(-25, "moderate"), act(-45, "moderate"), act(0, "aggressive")) == ("REDUCE", "SELL", "HOLD")
    assert act(90, "aggressive", unusual=60) == "AVOID"


def test_reasons_add_up_and_the_strongest_comes_first():
    f = measure(prices(drift=0.002), prices(2)["close"])
    points = price_points(parts(f, pd.Series(0.1, index=f.index))).iloc[-1]
    alert = shock(severity="CRITICAL")
    odd = ActivityItem(symbol="TCS", score=50, reasons=("9 accounts posted nearly the same text.",), posts=9)
    plain = score_share("TCS", 100, f.iloc[-1], points, 0.1, [], None, 0, None, None)
    s = score_share("TCS", 100, f.iloc[-1], points, 0.1, ["RSI"], -0.6, 4, alert, odd)
    assert s.score == pytest.approx(plain.score - 0.9 * 15 - 15 - 10, abs=0.2)
    sizes = [abs(r.points) for r in s.reasons]
    assert sizes == sorted(sizes, reverse=True) and len(sizes) <= 5
    assert any("sudden move today: down 6.1%" in r.text for r in s.reasons)


def test_costs_follow_the_indian_delivery_rates():
    # 100 000 rupees: STT 100, stamp 15 (buying), exchange and SEBI 3.17 with 18% GST 3.74, slippage 50
    assert backtest.cost(100_000, sale=False) == pytest.approx(168.74, abs=0.01)
    assert backtest.cost(100_000, sale=True) == pytest.approx(169.08, abs=0.01)


def test_a_trade_happens_at_the_next_opening_price():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(5)]
    opens, closes = np.array([100.0, 101, 102, 110, 90]), np.array([100.0, 102, 104, 112, 91])
    r = backtest.run(days, opens, closes, np.array([50.0, 50, -50, 0, 0]), "moderate")
    (trade,) = r.trades
    assert (trade.bought, trade.buy_price, trade.sold, trade.sell_price) == (days[1], 101, days[3], 110)
    assert r.strategy[-1] == pytest.approx(backtest.START + trade.profit, abs=1)
    assert trade.profit < 989 * 9 and r.costs > 300


def study(n=300, up=True) -> Study:
    closes = [100 + i * (0.1 if up else -0.1) for i in range(n)]
    names = ("trend", "momentum", "stretch", "forecast", "swings")
    return Study(
        symbol="TCS", days=[date(2026, 1, 1) + timedelta(days=i) for i in range(n)], opens=closes, closes=closes,
        parts={name: [1.0 if name in ("trend", "momentum") else 0.0] * n for name in names},
    )  # fmt: skip


def test_history_judges_each_week_once():
    found = views.history(study(), {}, "moderate")
    assert (found.right, found.judged) == (49, 49)  # 250 days, one signal each five days, the last week not over
    assert found.calls[0].right is None and len(found.calls) == 50
    assert views.history(study(up=False), {}, "moderate").right == 0
    live = views.history(study(), {study().days[-1]: (0.0, 0)}, "moderate")
    assert all(not c.live for c in live.calls)  # the live score that day was HOLD, so there is no call to show


def test_odds_say_how_often_it_went_right_beside_any_week():
    rows = pd.DataFrame({"score": [50.0] * 300 + [0.0] * 300, "later": [0.01, 0.01, -0.01] * 100 + [-0.01] * 300})
    odds = odds_of(rows)["moderate"]
    assert odds["BUY"].right == pytest.approx(2 / 3) and odds["BUY"].usual == pytest.approx(1 / 3)
    assert "SELL" not in odds


async def test_signal_pages(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        assert (await system.http.get("/api/signals")).json()["status"] is None
        assert (await system.http.get("/api/backtest?symbol=TCS")).status_code == 404
        async with Bus.open(redis_url, "real") as bus:
            store = SignalStore(system.storage)
            item = Scored(symbol="TCS", score=30, price=100, atr=2, unusual=0, reasons=[])
            status = SignalStatus(followed=1, learned=1, learning=False)
            await store.put_board(bus.client, SignalBoard(status=status, items=[item]), 60)
            await store.put_study(bus.client, study(1000))
        (one,) = (await system.http.get("/api/signals")).json()["items"]
        assert (one["action"], one["stop"], one["target"]) == ("ACCUMULATE", 96, 106)
        (one,) = (await system.http.get("/api/signals?profile=conservative")).json()["items"]
        assert (one["action"], one["stop"]) == ("HOLD", None)
        assert (await system.http.get("/api/signals/TCS/history")).json()["judged"] == 49
        result = (await system.http.get("/api/backtest?symbol=TCS&years=1")).json()
        assert len(result["days"]) == 366 and result["strategy_return"] < result["hold_return"]
        assert views.test(study(1000), 1, Weights(0, 0), "moderate").trades == []


class Past:
    async def get_history(self, symbol, interval, start, end):
        frame = prices(sum(map(ord, symbol)))
        return [
            Bar(symbol=symbol, interval=interval, ts=at.tz_localize(IST).to_pydatetime(), open=r.open, high=r.high,
                low=r.low, close=r.close, volume=1000, source="t", quality=Quality.DELAYED)
            for at, r in zip(frame.index, frame.itertuples(), strict=True)
        ]  # fmt: skip


async def test_the_service_learns_and_scores(database_url, redis_url):
    settings = Settings(_env_file=None, database_url=database_url, redis_url=redis_url)
    async with running(database_url, redis_url) as system, Bus.open(redis_url, "real") as bus:
        last = {s: float(prices(sum(map(ord, s)))["close"].iloc[-1]) for s in ("NIFTY 50", "TCS", "INFY")}
        await bus.publish(Update(quotes=[make_quote(s, p) for s, p in last.items()]))
        job = asyncio.create_task(
            run_signals(settings, Past(), now=lambda: OPEN_AT + timedelta(minutes=2), every=0.05, pause=0,
                        symbols=list(last))
        )  # fmt: skip
        for _ in range(80):
            if (found := (await system.http.get("/api/signals")).json())["items"]:
                break
            if job.done():
                job.result()
            await asyncio.sleep(0.5)
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        assert {i["symbol"] for i in found["items"]} == {"TCS", "INFY"}
        assert found["status"]["tested"] == 2 and found["status"]["learned"] == 2
        assert found["status"]["accuracy"]["forecasts"] > 100
        assert await system.storage.pool.fetchval("SELECT count(*) FROM real.signals") == 2


def test_scoring_waits_until_learning_is_complete(monkeypatch):
    """Scoring runs beside learning. It must not see a new model without the prices that belong to it."""
    past = {s: prices(sum(map(ord, s))) for s in ("NIFTY 50", "TCS")}
    quotes = {s: make_quote(s, 100) for s in past}
    analyst, seen = Analyst(), []
    real = worker.test

    def during(*args):
        seen.append(analyst.score(quotes, {}, [], {}, OPEN_AT))
        return real(*args)

    monkeypatch.setattr(worker, "test", during)
    analyst.learn(past)
    assert seen == [[]]
    assert len(analyst.score(quotes, {}, [], {}, OPEN_AT)) == 1


async def test_what_was_learned_today_survives_a_restart_of_a_free_host(database_url, redis_url, monkeypatch):
    past = {s: prices(sum(map(ord, s))) for s in ("NIFTY 50", "TCS", "INFY")}
    quotes = {s: make_quote(s, float(p["close"].iloc[-1])) for s, p in past.items()}
    first = Analyst()
    studies = first.learn(past)
    today = OPEN_AT.astimezone(IST).date()
    async with running(database_url, redis_url) as system:
        store = SignalStore(system.storage)
        assert await store.kept() is None
        await store.keep(today, first.packed(studies, past))
        day, lessons = await store.kept()
        again = Analyst()
        assert day == today and again.remember(lessons).studies == studies
        assert again.score(quotes, {}, [], {}, OPEN_AT) == first.score(quotes, {}, [], {}, OPEN_AT) != []
        assert (again.accuracy, again.odds, again.tested) == (first.accuracy, first.odds, first.tested)
        await store.keep(today + timedelta(days=1), "x")
        assert await system.storage.pool.fetchval("SELECT count(*) FROM real.lessons") == 1

        class Nobody:
            async def get_history(self, *args):
                raise AssertionError("asked for prices again")

        await store.keep(today, first.packed(studies, past))
        settings = Settings(_env_file=None, database_url=database_url, redis_url=redis_url, hosted=True)
        assert (await system.http.get("/api/candles?symbol=TCS&days=500")).json() == []
        monkeypatch.setattr(worker, "SOON", 0.1)
        job = asyncio.create_task(
            run_signals(settings, Nobody(), now=lambda: OPEN_AT + timedelta(minutes=2), every=60, symbols=list(past))
        )  # `every`: the first signals must not wait for the second round
        for symbol in ("NIFTY 50", "TCS", "INFY"):  # the prices come later than the lessons, and one by one
            await asyncio.sleep(0.5)
            await system.bus.publish(Update(quotes=[quotes[symbol]]))
        for _ in range(60):
            if len((found := (await system.http.get("/api/signals")).json())["items"]) == 2 or job.done():
                break
            await asyncio.sleep(0.1)
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        assert {i["symbol"] for i in found["items"]} == {"TCS", "INFY"}
        assert await store.study(system.bus.client, "TCS") == next(s for s in studies if s.symbol == "TCS")
        candles = (await system.http.get("/api/candles?symbol=TCS&days=500")).json()
        assert len(candles) == 500 and candles[-1]["close"] == pytest.approx(past["TCS"]["close"].iloc[-1])


async def test_the_first_start_of_a_day_uses_the_last_lessons_while_it_learns_again(database_url, redis_url):
    whole = {s: prices(sum(map(ord, s))) for s in ("NIFTY 50", "TCS", "INFY")}
    friday = pd.Timestamp("2026-12-18")
    past = {s: p[p.index < friday] for s, p in whole.items()}  # what was known when Friday began
    teacher = Analyst()
    lessons = teacher.packed(teacher.learn(past), past)

    class LearnsForEver(Past):
        async def get_history(self, symbol, interval, start, end):
            if end - start > timedelta(days=60):
                await asyncio.Event().wait()
            bars = await super().get_history(symbol, interval, start, end)
            if symbol == "INFY":  # split in two on the weekend, so its older prices changed too
                bars = [
                    b.model_copy(update={k: getattr(b, k) / 2 for k in ("open", "high", "low", "close")}) for b in bars
                ]
            return [b for b in bars if start <= b.ts < end]

    async with running(database_url, redis_url) as system:
        store = SignalStore(system.storage)
        await store.keep(friday.date(), lessons)
        quotes = {s: make_quote(s, float(p["close"].iloc[-1])) for s, p in whole.items()}
        await system.bus.publish(Update(quotes=list(quotes.values())))
        settings = Settings(_env_file=None, database_url=database_url, redis_url=redis_url, hosted=True)
        job = asyncio.create_task(
            run_signals(settings, LearnsForEver(), now=lambda: OPEN_AT + timedelta(minutes=2), every=60, pause=0,
                        symbols=list(whole))
        )  # fmt: skip
        for _ in range(60):
            if (found := (await system.http.get("/api/signals")).json())["items"] or job.done():
                break
            await asyncio.sleep(0.1)
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        assert found["status"]["learning"] is True
        teacher.past = {s: p.iloc[-400:] for s, p in whole.items() if s != "INFY"}
        (expected,) = teacher.score(quotes, {}, [], {}, OPEN_AT)
        (one,) = found["items"]  # not INFY: with half its prices changed, its chart would show a crash
        assert (one["symbol"], one["score"]) == ("TCS", expected.score)
        candles = (await system.http.get("/api/candles?symbol=TCS&days=500")).json()
        assert [c["day"] for c in candles[-2:]] == ["2026-12-17", "2026-12-18"]


def test_kept_prices_join_newer_ones_only_when_they_agree():
    day = [date(2026, 12, d) for d in (14, 15, 16, 17)]
    kept = Table(days=day[:3], rows=[[1, 1, 1, 10], [1, 1, 1, 11], [1, 1, 1, 12]])
    newer = Table(days=day[1:], rows=[[2, 2, 2, 11], [2, 2, 2, 12.01], [2, 2, 2, 13]])
    joined = kept.joined(newer)
    assert joined.days == day and [r[3] for r in joined.rows] == [10, 11, 12.01, 13]
    assert kept.joined(Table(days=day[1:], rows=[[1, 1, 1, 5.5], [1, 1, 1, 6], [1, 1, 1, 6.5]])) is None
    assert kept.joined(Table(days=day[3:], rows=[[1, 1, 1, 13]])) is None  # days in between may be missing
    assert kept.joined(Table(days=[], rows=[])) is None
