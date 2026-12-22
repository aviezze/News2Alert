import asyncio
import base64
import json
from datetime import timedelta

import pytest
from websockets.asyncio.server import serve
from yahoo_fake import OPEN_AT, FakeYahoo, chart
from yfinance.cache import _TzCache
from yfinance.data import YfData
from yfinance.pricing_pb2 import PricingData

from news2alert.models import Quality
from news2alert.providers.base import ProviderError, RateLimited
from news2alert.providers.yahoo import YahooProvider

NOW = OPEN_AT + timedelta(minutes=3, seconds=20)
ROWS = [(100, 102, 99, 101, 500), (101, 105, 101, 104, 700), (104, 104, 103, 103.5, 300)]


@pytest.fixture
def yahoo(monkeypatch):
    fake = FakeYahoo()
    for method in ("get", "cache_get"):
        monkeypatch.setattr(YfData, method, lambda self, url, params=None, timeout=30: fake.answer(url))
    return fake


@pytest.fixture
def naps():
    return []


def provider(naps, now=NOW, **kw):
    async def sleep(seconds):
        naps.append(seconds)
        await asyncio.sleep(0)

    return YahooProvider(**({"push": False, "now": lambda: now, "sleep": sleep} | kw))


async def first_quotes(p, symbols):
    """Everything from the first pass over the symbols."""
    quotes, bars = {}, []
    async for update in p.stream(symbols):
        quotes |= {q.symbol: q for q in update.quotes}
        bars += update.bars
        if len(quotes) == len(symbols):
            return quotes, bars


async def test_quote_values_and_label(yahoo, naps):
    yahoo.charts["TCS.NS"] = chart("TCS.NS", ROWS, OPEN_AT + timedelta(minutes=3), 103.5)
    quotes, _ = await first_quotes(provider(naps), ["TCS"])
    q = quotes["TCS"]
    assert (q.price, q.prev_close, q.open, q.high, q.low, q.volume) == (103.5, 100, 100, 105, 99, 1500)
    assert q.quality is Quality.DELAYED
    assert q.source == "yfinance"
    assert q.event_time == OPEN_AT + timedelta(minutes=3)


async def test_one_request_per_symbol(yahoo, naps):
    yahoo.charts["TCS.NS"] = chart("TCS.NS", ROWS, OPEN_AT + timedelta(minutes=3), 103.5)
    await first_quotes(provider(naps), ["TCS"])
    assert yahoo.requests[:1] == ["TCS.NS"]
    assert len(yahoo.requests) <= 2  # the second is the next pass starting


async def test_yahoo_is_never_asked_for_the_time_zone(yahoo, naps, monkeypatch):
    """yfinance keeps it in a file. When it cannot make that file, it asks again before every single price."""
    monkeypatch.setattr(_TzCache, "lookup", lambda self, key: None)
    yahoo.charts["TCS.NS"] = chart("TCS.NS", ROWS, OPEN_AT + timedelta(minutes=3), 103.5)
    p = provider(naps)
    assert len((await p.snapshot(["TCS"])).bars) == 3
    assert len(await p.get_history("TCS", "1m", OPEN_AT, OPEN_AT + timedelta(days=1))) == 3
    assert yahoo.requests == ["TCS.NS", "TCS.NS"]


async def test_indices_use_their_yahoo_names(yahoo, naps):
    yahoo.charts["^NSEI"] = chart("^NSEI", [(1, 1, 1, 1, 0)] * 2, OPEN_AT + timedelta(minutes=2), 25000.5, 24900)
    quotes, _ = await first_quotes(provider(naps), ["NIFTY 50"])
    assert quotes["NIFTY 50"].price == 25000.5
    assert quotes["NIFTY 50"].volume is None


async def test_blank_minutes_are_dropped_not_filled(yahoo, naps):
    rows = [ROWS[0], (None,) * 5, ROWS[2]]
    yahoo.charts["TCS.NS"] = chart("TCS.NS", rows, OPEN_AT + timedelta(minutes=3), 103.5)
    _, bars = await first_quotes(provider(naps), ["TCS"])
    assert [b.ts for b in bars] == [OPEN_AT, OPEN_AT + timedelta(minutes=2)]


async def test_unfinished_minute_is_not_reported_as_a_bar(yahoo, naps):
    yahoo.charts["TCS.NS"] = chart("TCS.NS", ROWS, OPEN_AT + timedelta(minutes=2, seconds=30), 103.5)
    _, bars = await first_quotes(provider(naps), ["TCS"])
    assert [b.close for b in bars] == [101, 104]


async def test_last_minute_is_kept_after_the_close(yahoo, naps):
    yahoo.charts["TCS.NS"] = chart("TCS.NS", ROWS, OPEN_AT + timedelta(minutes=2, seconds=58), 103.5)
    _, bars = await first_quotes(provider(naps, now=OPEN_AT.replace(hour=20)), ["TCS"])
    assert len(bars) == 3


async def test_one_missing_symbol_does_not_stop_the_rest(yahoo, naps):
    yahoo.charts["TCS.NS"] = chart("TCS.NS", ROWS, OPEN_AT + timedelta(minutes=3), 103.5)
    seen = set()
    async for update in provider(naps).stream(["INFY", "TCS"]):
        seen |= {q.symbol for q in update.quotes}
        if seen:
            break
    assert seen == {"TCS"}


async def test_blank_price_is_not_turned_into_a_quote(yahoo, naps):
    yahoo.charts["INFY.NS"] = chart("INFY.NS", [], OPEN_AT, None)
    yahoo.charts["TCS.NS"] = chart("TCS.NS", ROWS, OPEN_AT + timedelta(minutes=3), 103.5)
    async for update in provider(naps).stream(["INFY", "TCS"]):
        assert [q.symbol for q in update.quotes] == ["TCS"]
        break


async def test_everything_failing_raises_with_the_reason(yahoo, naps):
    yahoo.charts = {f"{s}.NS": ConnectionError("no route to Yahoo") for s in ("TCS", "INFY")}
    with pytest.raises(ProviderError, match="no route to Yahoo"):
        await first_quotes(provider(naps), ["TCS", "INFY"])


async def test_rate_limit_is_reported_as_such(yahoo, naps):
    yahoo.charts["TCS.NS"] = "429"
    with pytest.raises(RateLimited):
        await first_quotes(provider(naps), ["TCS"])


def charts_of(symbols, answer=None):
    return {f"{s}.NS": answer or chart(f"{s}.NS", ROWS, OPEN_AT + timedelta(minutes=3), 103.5) for s in symbols}


async def test_after_a_refusal_it_asks_half_as_often(yahoo, naps):
    symbols = ["TCS", "INFY", "ITC", "LT"]
    p, waits = provider(naps, requests_per_hour=1200), []
    for _ in range(3):
        yahoo.charts = charts_of(symbols, "429")
        with pytest.raises(RateLimited):
            await first_quotes(p, symbols)
        yahoo.charts = charts_of(symbols)
        naps.clear()
        await first_quotes(p, symbols)
        waits.append(naps[0])
    # Four shares at a time, from the first round on: 6 s each instead of 3, and never more than 8.
    assert waits == [24, 32, 32]


async def test_a_refusal_never_makes_a_slow_setting_faster(yahoo, naps):
    p = provider(naps, requests_per_hour=60)
    yahoo.charts["TCS.NS"] = ["429", *charts_of(["TCS"]).values()]
    with pytest.raises(RateLimited):
        await first_quotes(p, ["TCS"])
    naps.clear()
    await first_quotes(p, ["TCS"])
    assert naps[0] == 60


async def test_after_a_refusal_shares_without_a_price_come_first(yahoo, naps):
    symbols = ["TCS", "INFY", "ITC", "LT", "SBIN"]
    yahoo.charts = charts_of(symbols) | {"SBIN.NS": ["429", *charts_of(["SBIN"]).values()]}
    p = provider(naps)
    with pytest.raises(RateLimited):
        async for _ in p.stream(symbols):
            pass
    yahoo.requests.clear()
    async for update in p.stream(symbols):
        assert "SBIN" in [q.symbol for q in update.quotes]
        break


async def test_requests_stay_inside_the_hourly_budget(yahoo, naps):
    symbols = ["TCS", "INFY", "ITC", "LT", "SBIN", "NTPC", "ONGC", "TITAN"]
    for s in symbols:
        yahoo.charts[f"{s}.NS"] = chart(f"{s}.NS", ROWS, OPEN_AT + timedelta(minutes=3), 103.5)
    seen = 0
    async for update in provider(naps, requests_per_hour=1200).stream(symbols):
        seen += len(update.quotes)
        if seen >= 24:
            break
    # After the first quick pass, 1200 an hour means 3 s per request.
    assert sum(naps) == pytest.approx(16 * 3, rel=0.3)


async def test_polling_slows_down_when_the_market_is_closed(yahoo, naps):
    yahoo.charts["TCS.NS"] = chart("TCS.NS", ROWS, OPEN_AT.replace(hour=15, minute=30), 103.5)
    count = 0
    async for _ in provider(naps, now=OPEN_AT.replace(hour=22)).stream(["TCS"]):
        count += 1
        if count == 2:
            break
    assert max(naps) == 900


async def test_polling_wakes_up_for_the_open(yahoo, naps):
    yahoo.charts["TCS.NS"] = chart("TCS.NS", ROWS, OPEN_AT - timedelta(days=3), 103.5)
    count = 0
    async for _ in provider(naps, now=OPEN_AT.replace(hour=8, minute=58)).stream(["TCS"]):
        count += 1
        if count == 2:
            break
    assert max(naps) == pytest.approx(120)


async def test_daily_history(yahoo, naps):
    start = OPEN_AT.replace(day=14, hour=0, minute=0)
    yahoo.charts["TCS.NS"] = chart("TCS.NS", ROWS, NOW, 103.5, interval="1d", start=start)
    bars = await provider(naps).get_history("TCS", "1d", start, start + timedelta(days=7))
    assert [b.close for b in bars] == [101, 104, 103.5]
    assert bars[0].ts == start
    assert {b.interval for b in bars} == {"1d"}


async def test_patient_history_waits_until_yahoo_answers_again(yahoo, naps):
    start = OPEN_AT.replace(day=14, hour=0, minute=0)
    good = chart("TCS.NS", ROWS, NOW, 103.5, interval="1d", start=start)
    question = ("TCS", "1d", start, start + timedelta(days=7))
    yahoo.charts["TCS.NS"] = ["429"] * 5 + [good]
    assert len(await provider(naps, patient=True).get_history(*question)) == 3
    assert naps == [120, 240, 480, 900, 900]
    naps.clear()
    yahoo.charts["TCS.NS"] = "429"
    with pytest.raises(RateLimited):
        await provider(naps).get_history(*question)
    assert naps == []


async def test_push_messages_update_the_price_and_keep_the_day_figures(yahoo, naps):
    yahoo.charts["TCS.NS"] = chart("TCS.NS", ROWS, OPEN_AT + timedelta(minutes=3), 103.5)
    pushed_at = OPEN_AT + timedelta(minutes=3, seconds=40)
    message = PricingData(
        id="TCS.NS", price=106.05, time=int(pushed_at.timestamp() * 1000), change=6.05, day_volume=1600
    )
    subscribed = []

    async def yahoo_push(ws):
        subscribed.append(json.loads(await ws.recv()))
        await asyncio.sleep(0.2)
        await ws.send(json.dumps({"message": base64.b64encode(message.SerializeToString()).decode()}))
        await asyncio.sleep(1)

    async with serve(yahoo_push, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        p = YahooProvider(push=True, push_url=f"ws://127.0.0.1:{port}", now=lambda: NOW)
        async with asyncio.timeout(5):
            async for update in p.stream(["TCS"]):
                q = update.quotes[0]
                if q.event_time == pushed_at:
                    break
    assert subscribed == [{"subscribe": ["TCS.NS"]}]
    assert (q.price, q.prev_close, q.volume) == (106.05, 100, 1600)
    assert (q.open, q.high, q.low) == (100, 106.05, 99)
    assert q.quality is Quality.DELAYED


async def test_polling_survives_a_dead_push_stream(yahoo, naps):
    yahoo.charts["TCS.NS"] = chart("TCS.NS", ROWS, OPEN_AT + timedelta(minutes=3), 103.5)
    quotes, _ = await first_quotes(provider(naps, push=True, push_url="ws://127.0.0.1:1"), ["TCS"])
    assert quotes["TCS"].price == 103.5


async def test_snapshot_is_one_pass_over_every_symbol(yahoo, naps):
    for s in ("TCS", "ITC"):
        yahoo.charts[f"{s}.NS"] = chart(f"{s}.NS", ROWS, OPEN_AT + timedelta(minutes=3), 103.5)
    update = await provider(naps).snapshot(["TCS", "INFY", "ITC"])
    assert [q.symbol for q in update.quotes] == ["TCS", "ITC"]
    assert len(update.bars) == 6
    assert sorted(yahoo.requests) == ["INFY.NS", "ITC.NS", "TCS.NS"]


@pytest.mark.parametrize(
    ("yahoo_name", "symbol", "price", "hour", "noted"),
    [
        ("^BSESN", "SENSEX", 103.5, 16, True),  # still the last trading minute, long after the auction
        ("^BSESN", "SENSEX", 104.25, 16, False),  # Yahoo has caught up
        ("^BSESN", "SENSEX", 103.5, 15, False),  # the auction has not finished
        ("^NSEI", "NIFTY 50", 103.5, 16, False),
    ],
)
async def test_sensex_says_when_the_closing_auction_is_missing(yahoo, naps, yahoo_name, symbol, price, hour, noted):
    now = OPEN_AT.replace(hour=hour, minute=20)
    yahoo.charts[yahoo_name] = chart(yahoo_name, ROWS, OPEN_AT.replace(hour=15, minute=20), price)
    quotes, _ = await first_quotes(provider(naps, now=now), [symbol])
    assert bool(quotes[symbol].note) is noted
