import numpy as np
import pytest

from news2alert.radar.price import Day, learn, read


def steady_history(days=40, step=0.01, seed=1):
    """Days that each move about 1%, with 1,000 shares a minute."""
    rng = np.random.default_rng(seed)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, step, days)))
    quarters = np.full((20, 25), 15_000.0)
    moves = rng.normal(0, step / 5, (20, 25))
    return closes, moves, quarters


@pytest.fixture
def usual():
    return learn(*steady_history())


def day(moves, volume=1000.0, prev_close=100.0, market=None):
    """moves: percent from the previous close, one per minute."""
    prices = prev_close * (1 + np.array(moves, float) / 100)
    return Day(prev_close=prev_close, prices=prices, volumes=np.full(len(prices), volume), market=market)


def kinds(reading):
    return {s.kind for s in reading.signals}


def test_learning_needs_enough_days():
    closes, moves, volumes = steady_history()
    assert learn(closes[:10], moves, volumes) is None
    assert learn(closes, moves[:3], volumes[:3]) is None


def test_one_wild_day_does_not_change_what_is_usual():
    closes, moves, volumes = steady_history()
    wild = np.append(closes, closes[-1] * 0.8)
    assert learn(wild, moves, volumes).daily == pytest.approx(learn(closes, moves, volumes).daily, rel=0.1)


def test_an_ordinary_day_is_quiet(usual):
    assert read(day([0.4] * 120), usual).points < 5


def test_a_big_fall_is_explained_in_plain_numbers(usual):
    reading = read(day([-7.0] * 60, volume=4000), usual)
    assert reading.points > 50
    assert reading.direction == -1
    assert kinds(reading) >= {"day", "volume"}
    text = " ".join(s.text for s in reading.signals)
    assert "Down 7.0%" in text
    assert "4.0 times" in text


def test_a_fall_shared_by_the_whole_market_is_not_the_shares_own(usual):
    market = np.full(60, -4.0)
    assert read(day([-4.2] * 60, market=market), usual).points < 5
    assert read(day([-4.2] * 60), usual).points > 25


def test_a_sudden_burst_counts_even_when_the_day_is_flat(usual):
    calm_then_jump = [-1.0] * 100 + list(np.linspace(-1.0, 1.9, 10))
    reading = read(day(calm_then_jump), usual)
    assert "burst" in kinds(reading)
    assert reading.direction == 1


def test_heavy_trading_alone_is_not_a_shock(usual):
    assert read(day([0.2] * 100, volume=9000), usual).points <= 20


def test_nothing_to_say_without_prices(usual):
    assert read(day([]), usual).points == 0
    assert read(day([-8.0] * 3), None).points == 0


def test_volume_missing_is_not_zero_volume(usual):
    d = day([-7.0] * 60)
    reading = read(Day(d.prev_close, d.prices, None, None), usual)
    assert "volume" not in kinds(reading)
    assert reading.points > 30
