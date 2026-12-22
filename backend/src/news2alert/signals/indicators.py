"""Chart measures from daily prices. Every value on a day uses only that day and earlier ones."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    import pandas as pd

ENOUGH = 260  # days before a share can be read
NAMES = {
    "ret1": "today's move", "ret5": "the last week's move", "ret20": "the last month's move",
    "ret60": "the last three months' move", "ret120": "the last six months' move", "year": "the past year's climb or fall",
    "rsi": "RSI", "macd": "MACD", "ema21": "the 21-day average", "ema50": "the 50-day average",
    "ema200": "the 200-day average", "cross": "the gap between the 50 and 200-day averages",
    "band": "its place in the Bollinger bands", "width": "the width of the Bollinger bands",
    "atr": "how much the share usually swings", "high": "the distance from its one-year high",
    "close_in_day": "where in the day's range it closed", "rel20": "the last month against the Nifty",
    "rel60": "the last three months against the Nifty",
}  # fmt: skip


def _ema(x: pd.Series, n: int) -> pd.Series:
    return x.ewm(span=n, adjust=False, min_periods=n).mean()


def _wilder(x: pd.Series, n: int = 14) -> pd.Series:
    return x.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def measure(day: pd.DataFrame, market: pd.Series) -> pd.DataFrame:
    """day: open, high, low, close by date. market: the Nifty's close. Moves are in units of the share's usual day."""
    import pandas as pd

    c, h, low = day["close"], day["high"], day["low"]
    before = c.shift()
    swing = _wilder(pd.concat([h - low, (h - before).abs(), (low - before).abs()], axis=1).max(axis=1))
    usual = swing / c
    f = pd.DataFrame(index=day.index)
    for n in (1, 5, 20, 60, 120):
        f[f"ret{n}"] = np.log(c / c.shift(n)) / usual / np.sqrt(n)
    f["year"] = np.log(c.shift(21) / c.shift(250)) / usual / 15
    change = c.diff()
    up, down = _wilder(change.clip(lower=0)), _wilder((-change).clip(lower=0))
    f["rsi"] = 100 * up / (up + down)
    line = _ema(c, 12) - _ema(c, 26)
    f["macd"] = (line - line.ewm(span=9, adjust=False).mean()) / swing
    for n in (21, 50, 200):
        f[f"ema{n}"] = (c / _ema(c, n) - 1) / usual
    f["cross"] = (_ema(c, 50) / _ema(c, 200) - 1) / usual
    spread = c.rolling(20).std()
    f["band"] = (c - c.rolling(20).mean()) / (2 * spread)
    f["width"] = spread / c
    f["atr"] = usual
    f["high"] = (c / h.rolling(250).max() - 1) / usual
    f["close_in_day"] = (c - low) / (h - low).replace(0, np.nan)
    nifty = market.reindex(day.index).ffill()
    for n in (20, 60):
        f[f"rel{n}"] = np.log(c / c.shift(n)) - np.log(nifty / nifty.shift(n))
    return f.replace([np.inf, -np.inf], np.nan)
