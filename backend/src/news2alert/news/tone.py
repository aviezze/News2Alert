"""Sums up how recent coverage of a company reads. It describes the news; it is not a view on the share."""

import math
from datetime import datetime, timedelta

from pydantic import BaseModel

from .feeds import SOURCES
from .models import NewsItem, Tone

WINDOW = timedelta(hours=48)
ENOUGH = 3
HALF_LIFE = {"social": timedelta(hours=4)}
NORMAL_HALF_LIFE = timedelta(hours=12)
CREDIBILITY = {s.name: s.credibility for s in SOURCES} | {"bluesky": 0.4}
OTHER = 0.7


class ToneSummary(BaseModel):
    items: int  # promotional posts not included
    bullish: int
    bearish: int
    neutral: int
    promotional: int
    score: float | None  # -1 to 1; None when there is too little to go on


def weight(item: NewsItem, now: datetime) -> float:
    age = max(now - item.published_at, timedelta(0)) / HALF_LIFE.get(item.kind, NORMAL_HALF_LIFE)
    heard = 1 + math.log10(1 + item.reach) + 0.5 * len(item.also)
    return CREDIBILITY.get(item.source, OTHER) * heard * 0.5**age / max(len(item.symbols), 1)


def summarise(items: list[NewsItem], now: datetime) -> ToneSummary:
    fair = [n for n in items if not n.promo]
    weights = [weight(n, now) for n in fair]
    total = sum(weights)
    score = sum(w * n.score for w, n in zip(weights, fair, strict=True)) / total if total else None
    good, bad = (sum(n.tone is tone for n in fair) for tone in (Tone.BULLISH, Tone.BEARISH))
    return ToneSummary(
        items=len(fair),
        bullish=good,
        bearish=bad,
        neutral=len(fair) - good - bad,  # mixed ones too
        promotional=len(items) - len(fair),
        score=score if len(fair) >= ENOUGH else None,
    )
