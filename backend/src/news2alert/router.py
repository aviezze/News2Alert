import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from datetime import UTC, datetime, timedelta

import structlog

from .market.clock import market_status
from .models import ProviderStatus, Quality, Update
from .providers.base import LONGEST_WAIT, RATE_LIMIT_WAIT, PriceProvider, ProviderError, RateLimited

log = structlog.get_logger()

FIRST_WAIT = 15.0
QUIET_HOURS = 960.0  # extra silence allowed while the market is closed


class PriceRouter:
    """Streams from the first provider that works and goes back to a better one when it recovers."""

    def __init__(
        self,
        providers: Sequence[PriceProvider],
        on_status: Callable[[list[ProviderStatus]], Awaitable[None]],
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self._providers = list(providers)
        self._on_status = on_status
        self._now = now
        self._sleep = sleep
        self._status = [ProviderStatus(name=p.name, quality=p.quality, state="standby") for p in providers]
        self._failures = [0] * len(self._providers)

    async def updates(self, symbols: list[str]) -> AsyncIterator[Update]:
        while True:
            index = self._pick()
            if index is None:
                wake = min(s.retry_at for s in self._status if s.retry_at)
                await self._sleep(max(0.0, (wake - self._now()).total_seconds()))
                continue
            await self._set(index, state="connecting", detail="")
            stream = self._providers[index].stream(symbols)
            try:
                while True:
                    async with asyncio.timeout(self._patience(index)):
                        update = await anext(stream)
                    self._failures[index] = 0
                    self._status[index].last_update = self._now()
                    if self._status[index].state != "up":
                        await self._set(index, state="up", detail="", retry_at=None)
                    yield update
                    better = self._pick()
                    if better is not None and better < index:
                        await self._set(index, state="standby")
                        break
            except TimeoutError:
                await self._fail(index, ProviderError("No prices arrived in time"))
            except Exception as error:
                await self._fail(index, error)
            finally:
                await stream.aclose()

    def status(self) -> list[ProviderStatus]:
        return [s.model_copy() for s in self._status]

    def _pick(self) -> int | None:
        now = self._now()
        ready = (i for i, s in enumerate(self._status) if s.retry_at is None or s.retry_at <= now)
        return next(ready, None)

    def _patience(self, index: int) -> float:
        provider = self._providers[index]
        quiet = provider.quality is not Quality.DEMO and not market_status(self._now()).is_open
        return provider.stall_after + (QUIET_HOURS if quiet else 0)

    async def _fail(self, index: int, error: Exception) -> None:
        limited = isinstance(error, RateLimited)
        wait = min((RATE_LIMIT_WAIT if limited else FIRST_WAIT) * 2 ** self._failures[index], LONGEST_WAIT)
        self._failures[index] += 1
        log.warning("provider.failed", provider=self._providers[index].name, error=str(error), retry_seconds=wait)
        await self._set(
            index,
            state="rate_limited" if limited else "down",
            detail=str(error) or type(error).__name__,
            retry_at=self._now() + timedelta(seconds=wait),
        )

    async def _set(self, index: int, **changes) -> None:
        self._status[index] = self._status[index].model_copy(update=changes)
        await self._on_status(self.status())
