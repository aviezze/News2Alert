from datetime import datetime, timedelta

import pytest

from news2alert.market.clock import IST
from news2alert.market.universe import tracked
from news2alert.models import Bar, Quality
from news2alert.providers.demo import DemoProvider
from news2alert.providers.demo_pack import Pack, choose_pack, load, save, simulate

NINE_15 = datetime(2026, 12, 18, 9, 15, tzinfo=IST)


def bar(minute: int, o, h, l, c, v=100, symbol="TCS") -> Bar:  # noqa: E741
    return Bar(
        symbol=symbol,
        interval="1m",
        ts=NINE_15 + timedelta(minutes=minute),
        open=o,
        high=h,
        low=l,
        close=c,
        volume=v,
        source="demo",
        quality=Quality.DEMO,
    )


def small_pack() -> Pack:
    return Pack(
        kind="recorded",
        label="test",
        prev_close={"TCS": 100.0},
        bars=[bar(0, 100, 105, 99, 104), bar(1, 104, 120, 90, 110), bar(2, 110, 111, 109, 109)],
    )


async def collect(provider, symbols, count):
    out = []
    async for update in provider.stream(symbols):
        out.append(update)
        if len(out) == count:
            return out


@pytest.fixture
def naps():
    return []


@pytest.fixture
def no_wait(naps):
    async def sleep(seconds):
        naps.append(seconds)

    return sleep


async def test_replay_never_shows_a_later_high_or_low(no_wait):
    first, second, _ = await collect(DemoProvider(small_pack(), 60, sleep=no_wait), ["TCS"], 3)
    q = first.quotes[0]
    assert (q.price, q.high, q.low, q.volume) == (104, 105, 99, 100)
    q = second.quotes[0]
    assert (q.price, q.high, q.low, q.volume) == (110, 120, 90, 200)


async def test_bar_is_emitted_when_it_closes(no_wait):
    first = (await collect(DemoProvider(small_pack(), 60, sleep=no_wait), ["TCS"], 1))[0]
    assert first.bars[0].ts == NINE_15
    assert first.quotes[0].event_time == NINE_15 + timedelta(minutes=1)


async def test_everything_is_marked_demo_and_keeps_previous_close(no_wait):
    for update in await collect(DemoProvider(small_pack(), 60, sleep=no_wait), ["TCS"], 3):
        assert {x.quality for x in update.quotes + update.bars} == {Quality.DEMO}
        assert update.quotes[0].prev_close == 100


async def test_replay_loops_and_resets_the_day(no_wait):
    again = (await collect(DemoProvider(small_pack(), 60, sleep=no_wait), ["TCS"], 4))[3].quotes[0]
    assert (again.price, again.high, again.volume) == (104, 105, 100)


async def test_speed_sets_the_wait(no_wait, naps):
    await collect(DemoProvider(small_pack(), 30, sleep=no_wait), ["TCS"], 2)
    assert naps[0] == pytest.approx(2.0)


async def test_history_is_cut_to_the_range(no_wait):
    p = DemoProvider(small_pack(), 60, sleep=no_wait)
    got = await p.get_history("TCS", "1m", NINE_15 + timedelta(minutes=1), NINE_15 + timedelta(minutes=2))
    assert [b.ts for b in got] == [NINE_15 + timedelta(minutes=1)]


def test_simulated_prices_cannot_pass_for_real_ones():
    pack = simulate(tracked(), seed=7)
    assert pack.kind == "simulated"
    assert all(
        pack.prev_close[s] == 1000 for s in tracked() if s not in ("INDIA VIX",) and "NIFTY" not in s and s != "SENSEX"
    )
    assert len({b.ts for b in pack.bars}) == 375
    assert simulate(tracked(), seed=7) == pack


def test_pack_round_trip(tmp_path):
    path = save(small_pack(), tmp_path / "2026-12-18.json.gz")
    assert load(path) == small_pack()


def test_auto_prefers_the_newest_recording(tmp_path):
    assert choose_pack("auto", tmp_path, ["TCS"]).kind == "simulated"
    save(small_pack().model_copy(update={"label": "old"}), tmp_path / "2026-12-17.json.gz")
    save(small_pack().model_copy(update={"label": "new"}), tmp_path / "2026-12-18.json.gz")
    assert choose_pack("auto", tmp_path, ["TCS"]).label == "new"
    assert choose_pack("simulated", tmp_path, ["TCS"]).kind == "simulated"


def test_unknown_pack_name_is_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="2020-01-01"):
        choose_pack("2020-01-01", tmp_path, ["TCS"])
