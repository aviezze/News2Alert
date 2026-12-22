import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from itertools import groupby

from ..models import Bar, Quality, Quote, Update
from .demo_pack import Pack

MINUTE = timedelta(minutes=1)


class DemoProvider:
    """Replays one day of minute bars in a loop. A bar appears only once its minute is over."""

    quality = Quality.DEMO

    def __init__(self, pack: Pack, speed: float, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep):
        self.pack = pack
        self.name = f"Replay ({pack.kind})"
        self._pause = 60 / speed
        self._sleep = sleep
        self.stall_after = max(10.0, 3 * self._pause)

    async def stream(self, symbols: list[str]) -> AsyncIterator[Update]:
        wanted = set(symbols)
        bars = sorted((b for b in self.pack.bars if b.symbol in wanted), key=lambda b: b.ts)
        if not bars:
            raise ValueError("this replay file has none of the requested symbols")
        minutes = [list(group) for _, group in groupby(bars, key=lambda b: b.ts)]
        while True:
            day: dict[str, Quote] = {}
            for minute in minutes:
                await self._sleep(self._pause)
                for bar in minute:
                    day[bar.symbol] = self._quote(bar, day.get(bar.symbol))
                yield Update(quotes=[day[b.symbol] for b in minute], bars=minute)

    def _quote(self, bar: Bar, so_far: Quote | None) -> Quote:
        volume = bar.volume
        if so_far and volume is not None:
            volume += so_far.volume or 0
        return Quote(
            symbol=bar.symbol,
            price=bar.close,
            prev_close=self.pack.prev_close.get(bar.symbol),
            open=so_far.open if so_far else bar.open,
            high=max(so_far.high, bar.high) if so_far else bar.high,
            low=min(so_far.low, bar.low) if so_far else bar.low,
            volume=volume,
            event_time=bar.ts + MINUTE,
            received_time=datetime.now(UTC),
            source=bar.source,
            quality=Quality.DEMO,
        )

    async def get_history(self, symbol: str, interval: str, start: datetime, end: datetime) -> list[Bar]:
        return [b for b in self.pack.bars if b.symbol == symbol and b.interval == interval and start <= b.ts < end]
