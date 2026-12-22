"""Made-up headlines for DEMO mode. Each one says so in its own text."""

import random
from datetime import datetime

from ..market.universe import INDICES, instruments, tracked
from ..providers.demo_pack import Headline
from .feeds import item_id
from .models import RawItem

LINES = (
    "{} profit rises more than expected", "{} wins a large order", "{} upgraded by a brokerage", "{} raises its outlook",
    "{} profit falls on weak demand", "{} slips as costs climb", "{} faces a tax demand", "{} misses sales estimates",
    "{} to hold its board meeting next week", "{} names a new finance chief", "{} schedules an analyst call",
)  # fmt: skip
MARKET = ("Indices drift in quiet trade", "Foreign investors turn buyers", "Oil prices climb, rupee weakens")


def recorded_item(h: Headline) -> RawItem:
    """A headline that belongs to a replayed day."""
    return RawItem(
        id=item_id("demo", h.published_at.isoformat(), h.title),
        source="demo",
        label=h.label,
        kind="news",
        title=h.title,
        url=h.url,
        published_at=h.published_at,
        symbols=(h.symbol,),
    )


class DemoNews:
    def __init__(self, seed: int = 7):
        self._random = random.Random(seed)
        skip = {i.symbol for i in INDICES}
        self._names = {i.symbol: i.name for i in instruments() if i.symbol in set(tracked()) - skip}

    def next(self, now: datetime) -> RawItem:
        if self._random.random() < 0.15:
            symbols, line = (), self._random.choice(MARKET)
        else:
            symbol = self._random.choice(list(self._names))
            symbols, line = (symbol,), self._random.choice(LINES).format(self._names[symbol])
        return RawItem(
            id=item_id("demo", now.isoformat(), line),
            source="demo",
            label="Simulated news",
            kind="news",
            title=f"Simulated: {line}",
            published_at=now,
            symbols=symbols,
            market=not symbols,
        )
