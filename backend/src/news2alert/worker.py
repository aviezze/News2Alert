"""Pulls prices from the active provider and hands them to Redis and PostgreSQL."""

import asyncio
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

import asyncpg
import redis.exceptions
import structlog

from .bus import Bus, Replay, WorkerStatus
from .config import Settings
from .market.universe import tracked
from .models import ProviderStatus, Update
from .providers.base import PriceProvider
from .providers.demo import DemoProvider
from .providers.demo_pack import choose_pack
from .providers.yahoo import YahooProvider
from .router import PriceRouter
from .storage import Storage

log = structlog.get_logger()

HEARTBEAT = 5
STATUS_TTL = 20
RECONNECT = 5


def build_providers(settings: Settings, symbols: list[str]) -> list[PriceProvider]:
    """Demo is never in the list for real prices, so a failure cannot fall back to it."""
    if settings.data_mode == "demo":
        pack = choose_pack(settings.demo_pack, Path(settings.recorded_dir), symbols)
        return [DemoProvider(pack, settings.demo_speed)]
    return [YahooProvider(requests_per_hour=settings.yahoo_requests_per_hour, push=settings.yahoo_push)]


async def run(
    settings: Settings,
    providers: Sequence[PriceProvider] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> None:
    symbols = tracked()
    providers = providers or build_providers(settings, symbols)
    replay = None
    if isinstance(providers[0], DemoProvider):
        demo = providers[0]
        replay = Replay(
            kind=demo.pack.kind, label=demo.pack.label, speed=settings.demo_speed, max_silence=demo.stall_after
        )

    async with (
        Storage.open(settings.database_url.get_secret_value(), settings.namespace) as storage,
        Bus.open(settings.redis_url.get_secret_value(), settings.namespace) as bus,
    ):
        if settings.data_mode == "demo":
            await storage.clear()
            await bus.clear()

        async def report(statuses: list[ProviderStatus]) -> None:
            await bus.set_worker_status(WorkerStatus(providers=statuses, replay=replay), STATUS_TTL)

        router = PriceRouter(providers, on_status=report, now=now)

        async def heartbeat() -> None:
            while True:
                await report(router.status())
                await asyncio.sleep(HEARTBEAT)

        async def pump() -> None:
            async for update in router.updates(symbols):
                sent = await bus.publish(update)
                await storage.write(Update(quotes=sent.quotes, bars=update.bars))

        async with asyncio.TaskGroup() as group:
            group.create_task(heartbeat())
            group.create_task(pump())


async def run_forever(settings: Settings) -> None:
    """Starts again after the database or Redis goes away, for example when the laptop wakes up."""
    log.info("worker.start", data_mode=settings.data_mode)
    while True:
        try:
            await run(settings)
        except* (OSError, redis.exceptions.RedisError, asyncpg.PostgresError, asyncpg.InterfaceError) as group:
            log.warning("worker.reconnecting", error=str(group.exceptions[0]), retry_seconds=RECONNECT)
        await asyncio.sleep(RECONNECT)
