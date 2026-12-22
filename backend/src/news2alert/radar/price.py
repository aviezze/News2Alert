"""How unusual is this share's day so far? Compared with its own past and with the whole market.

Everything here is arithmetic on minute prices, so the same code reads live days, replays and old days.
"""

from typing import NamedTuple

import numpy as np

SLOT = 15  # minutes
SLOTS = 25
MIN_CLOSES = 20
MIN_DAYS = 5
SMALLEST_MOVE = 1.5  # percent; below this nothing is called a sudden move


class Usual(NamedTuple):
    daily: float  # a usual day's move, in percent
    burst: np.ndarray  # a usual quarter-hour's move for each quarter-hour of the day, in percent
    volume: np.ndarray  # shares usually traded by the end of each quarter-hour


class Day(NamedTuple):
    prev_close: float
    prices: np.ndarray  # one per finished minute since 09:15
    volumes: np.ndarray | None  # shares per minute
    market: np.ndarray | None  # the Nifty's percent change at the same minutes


class Signal(NamedTuple):
    kind: str
    points: float
    text: str
    direction: int = 0


class Reading(NamedTuple):
    points: float = 0
    direction: int = 0
    move: float = 0  # percent since the previous close
    signals: tuple[Signal, ...] = ()


def _typical(values: np.ndarray) -> float:
    """Like a standard deviation, but one wild day cannot stretch it."""
    values = values[np.isfinite(values)]
    return 1.4826 * float(np.median(np.abs(values - np.median(values)))) if len(values) else float("nan")


def learn(closes: np.ndarray, moves: np.ndarray, volumes: np.ndarray) -> Usual | None:
    """closes: past daily closes. moves, volumes: past days by quarter-hour (percent, shares)."""
    closes = np.asarray(closes, float)
    if len(closes) < MIN_CLOSES or len(moves) < MIN_DAYS:
        return None
    daily = max(_typical(100 * np.diff(np.log(closes[-61:]))), 0.4)
    first, rest = _typical(moves[:, :1].ravel()), _typical(moves[:, 2:].ravel())
    burst = np.full(SLOTS, rest)
    burst[0], burst[1] = first, (first + rest) / 2
    typical_volume = np.nanmean(volumes, axis=0) if np.isfinite(volumes).any() else np.full(SLOTS, np.nan)
    return Usual(daily, np.maximum(burst, daily / 10), np.cumsum(typical_volume))


def _share(value: float, start: float, full: float) -> float:
    return min(1.0, max(0.0, (value - start) / (full - start)))


def _times(value: float) -> str:
    return f"{value:.0f}" if value >= 10 else f"{value:.1f}"


def read(day: Day, usual: Usual | None) -> Reading:
    """The state of the day after its last finished minute."""
    now = len(day.prices)
    if usual is None or now == 0 or not day.prev_close or not np.isfinite(day.prices[-1]):
        return Reading()
    path = 100 * (day.prices / day.prev_close - 1)
    move = float(path[-1])
    market = np.zeros(now) if day.market is None else day.market[:now]
    own = path - market
    signals = []

    gap = own[-1] / usual.daily
    day_points = 55 * _share(abs(gap), 1.9, 6.0) if abs(own[-1]) >= SMALLEST_MOVE else 0.0
    if day_points:
        beside = "" if day.market is None else f", while the Nifty is {_signed(float(market[-1]))}"
        signals.append(
            Signal(
                "day",
                day_points,
                f"{'Up' if move > 0 else 'Down'} {abs(move):.1f}% today{beside}. "
                f"That is about {_times(abs(gap))} times its usual daily move.",
            )
        )

    burst_points, burst = 0.0, 0.0
    if now > SLOT:
        burst = float(np.nan_to_num(own[-1] - own[-1 - SLOT]))
        size = abs(burst) / usual.burst[min(SLOTS - 1, (now - 1) // SLOT)]
        burst_points = 45 * _share(size, 5.0, 14.0) if abs(burst) >= SMALLEST_MOVE * 0.6 else 0.0
        if burst_points:
            signals.append(
                Signal(
                    "burst",
                    burst_points,
                    f"{'Rose' if burst > 0 else 'Fell'} {abs(burst):.1f}% in 15 minutes, "
                    f"about {_times(size)} times what is usual.",
                )
            )

    volume_points = 0.0
    if day.volumes is not None and np.isfinite(usual.volume).all() and usual.volume[-1] > 0:
        expected = float(np.interp(now, np.arange(SLOTS + 1) * SLOT, np.concatenate([[0], usual.volume])))
        ratio = float(np.nansum(day.volumes)) / expected if expected else 0.0
        volume_points = 20 * _share(ratio, 1.6, 5.0) if now >= 5 else 0.0
        if not day_points and not burst_points:
            volume_points /= 2  # busy trading at a steady price is worth less notice
        if volume_points:
            signals.append(
                Signal("volume", volume_points, f"Trading is {_times(ratio)} times as heavy as usual for this time.")
            )

    price_points = max(day_points, burst_points) + 0.4 * min(day_points, burst_points)
    leading = own[-1] if day_points >= burst_points else burst
    return Reading(
        points=min(100.0, price_points + volume_points),
        direction=int(np.sign(leading)) if price_points else 0,
        move=move,
        signals=tuple(signals),
    )


def _signed(value: float) -> str:
    if abs(value) < 0.05:
        return "flat"
    return f"{'+' if value >= 0 else '\u2212'}{abs(value):.1f}%"
