from collections.abc import AsyncIterator
from datetime import datetime
from typing import Protocol

from ..models import Bar, Quality, Update

RATE_LIMIT_WAIT = 120.0  # seconds of silence after "too many requests", twice as long each time in a row
LONGEST_WAIT = 900.0


class ProviderError(Exception):
    """The provider cannot serve prices right now."""


class RateLimited(ProviderError):
    """The provider asked us to slow down."""


class PriceProvider(Protocol):
    name: str
    quality: Quality
    stall_after: float  # seconds of silence, while the market is open, that count as a failure

    def stream(self, symbols: list[str]) -> AsyncIterator[Update]: ...

    async def get_history(self, symbol: str, interval: str, start: datetime, end: datetime) -> list[Bar]: ...
