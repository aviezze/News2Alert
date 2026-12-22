"""Turns the readings into one score from -100 to 100, an action, and the reasons for it."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Literal, NamedTuple

import numpy as np
from pydantic import BaseModel

from ..radar.models import ActivityItem, Shock
from .forecast import AHEAD

if TYPE_CHECKING:
    import pandas as pd

Action = Literal["BUY", "ACCUMULATE", "HOLD", "REDUCE", "SELL", "AVOID"]
Profile = Literal["conservative", "moderate", "aggressive"]
# Score needed to buy, and to buy a little; the same distances below zero to sell and to reduce.
THRESHOLDS: dict[str, tuple[float, float]] = {
    "conservative": (50, 32),
    "moderate": (40, 22),
    "aggressive": (28, 14),
}
STOP, TARGET = 2.0, 3.0  # in average daily ranges
TOO_UNUSUAL = 60
CHART, FORECAST = 50, 20  # weights that past prices can test
NEWS, SHOCK, UNUSUAL, SWINGS = 15, 15, 20, 10
SHOCK_SIZE = {"LOW": 0.3, "MEDIUM": 0.55, "HIGH": 0.8, "CRITICAL": 1.0}


class Reason(BaseModel):
    text: str
    points: float


class Scored(BaseModel):
    """What is known about one share, before the reader's risk profile."""

    symbol: str
    score: float
    price: float
    atr: float  # average daily range, in rupees
    unusual: int
    reasons: list[Reason]


class Weights(NamedTuple):
    chart: float = CHART
    forecast: float = FORECAST


USUAL = Weights()


def _clip(x):
    return np.clip(x, -1, 1)


def parts(f: pd.DataFrame, forecast: pd.Series) -> pd.DataFrame:
    """Each reading from -1 to 1. Works for one day or for years of them."""
    import pandas as pd

    usual = f["atr"].rolling(250, min_periods=60).median()
    return pd.DataFrame(
        {
            "trend": (_clip(f["ema200"] / 6) + _clip(f["cross"] / 4)) / 2,
            "momentum": (_clip(f["macd"] / 0.4) + _clip(f["ret20"] / 1.2)) / 2,
            "stretch": -_clip((f["rsi"] - 70).clip(lower=0) / 15) + _clip((30 - f["rsi"]).clip(lower=0) / 15),
            "forecast": _clip(forecast / 0.25),
            "swings": ((f["atr"] / usual - 1.3) / 0.7).clip(0, 1),
        }
    ).fillna(0)


def price_points(p: pd.DataFrame, weights: Weights = USUAL) -> pd.DataFrame:
    import pandas as pd

    return pd.DataFrame(
        {
            "trend": 0.5 * weights.chart * p["trend"],
            "momentum": 0.3 * weights.chart * p["momentum"],
            "stretch": 0.2 * weights.chart * p["stretch"],
            "forecast": weights.forecast * p["forecast"],
            "swings": -SWINGS * p["swings"],
        }
    )


def act(score: float, profile: str, unusual: int = 0) -> Action:
    strong, some = THRESHOLDS[profile]
    if unusual >= TOO_UNUSUAL:
        return "AVOID"
    if score >= some:
        return "BUY" if score >= strong else "ACCUMULATE"
    if score <= -some:
        return "SELL" if score <= -strong else "REDUCE"
    return "HOLD"


def _side(value: float) -> str:
    return "above" if value >= 0 else "below"


def score_share(
    symbol: str,
    price: float,
    f: pd.Series,
    points: pd.Series,
    expected: float,
    leans_on: list[str],
    tone: float | None,
    stories: int,
    shock: Shock | None,
    activity: ActivityItem | None,
) -> Scored:
    away = 100 * f["ema200"] * f["atr"]
    week = 100 * expected * f["atr"] * math.sqrt(AHEAD)
    lines = f"Its 50-day average is {_side(f['cross'])} its 200-day average."
    trend = f"It is {abs(away):.1f}% {_side(away)} its 200-day average."
    if points["trend"] * f["cross"] > 0 > f["ema200"] * f["cross"]:
        trend = lines
    because = f", mostly because of {' and '.join(leans_on)}" if leans_on else ""
    cooled = "risen fast and may pause" if points["stretch"] < 0 else "fallen fast and may recover"
    found = [
        (points["trend"], trend),
        (points["momentum"], f"Its recent push (MACD and the last month) is {'up' if points['momentum'] > 0 else 'down'}."),
        (points["stretch"], f"RSI is {f['rsi']:.0f}: it has {cooled}."),
        (points["forecast"], f"The price model leans to {week:+.1f}% over the next week{because}."),
        (points["swings"], "It is swinging much more than it usually does."),
    ]  # fmt: skip
    if tone is not None:
        reads = "well" if tone > 0 else "badly"
        found.append((NEWS * max(-1, min(1, tone * 1.5)), f"Recent news reads {reads} ({stories} stories)."))
    if shock is not None:
        size = SHOCK * SHOCK_SIZE[shock.severity] * shock.direction
        found.append((size, f"A sudden move today: {'up' if shock.move > 0 else 'down'} {abs(shock.move):.1f}%."))
    unusual = activity.score if activity else 0
    if unusual >= 20:
        found.append((-UNUSUAL * unusual / 100, f"Unusual activity is {unusual} out of 100. {activity.reasons[0]}"))
    reasons = sorted((Reason(text=t, points=round(float(p), 1)) for p, t in found), key=lambda r: -abs(r.points))
    total = max(-100.0, min(100.0, float(sum(p for p, _ in found))))
    return Scored(
        symbol=symbol, score=round(total, 1), price=price, atr=round(float(f["atr"]) * price, 2), unusual=unusual,
        reasons=[r for r in reasons if abs(r.points) >= 1][:5],
    )  # fmt: skip
