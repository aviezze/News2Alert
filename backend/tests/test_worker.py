import asyncio

import pytest
from conftest import OPEN_AT, make_bar, make_quote

from news2alert.bus import Bus
from news2alert.config import Settings
from news2alert.models import Quality, Update
from news2alert.providers.base import ProviderError
from news2alert.storage import Storage
from news2alert.worker import run


@pytest.fixture
def settings(database_url, redis_url, tmp_path):
    def make(**kw):
        return Settings(
            _env_file=None, database_url=database_url, redis_url=redis_url, recorded_dir=str(tmp_path), **kw
        )

    return make


async def until(check, seconds=8):
    async with asyncio.timeout(seconds):
        while not (value := await check()):
            await asyncio.sleep(0.05)
        return value


async def test_demo_fills_redis_and_the_database(settings):
    s = settings(data_mode="demo", demo_speed=3600)
    async with Bus.open(s.redis_url.get_secret_value(), "demo") as bus:
        task = asyncio.create_task(run(s))
        try:
            quotes = await until(bus.latest)
            assert len(quotes) == 55
            assert {q.quality for q in quotes} == {Quality.DEMO}
            status = await until(bus.worker_status)
            assert status.replay.kind == "simulated"
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    async with Storage.open(s.database_url.get_secret_value(), "demo") as storage:
        assert await storage.count("bars") >= 55


class Fake:
    name, quality, stall_after = "fake", Quality.DELAYED, 5

    def __init__(self, *updates, error=None):
        self.updates, self.error = updates, error

    async def stream(self, symbols):
        for update in self.updates:
            yield update
        if self.error:
            raise self.error
        await asyncio.sleep(60)


async def test_late_price_is_neither_published_nor_stored(settings):
    s = settings()
    fake = Fake(
        Update(quotes=[make_quote(price=101, minute=5)], bars=[make_bar()]),
        Update(quotes=[make_quote(price=90, minute=4)], bars=[make_bar(minute=1)]),
    )
    async with (
        Bus.open(s.redis_url.get_secret_value(), "real") as bus,
        Storage.open(s.database_url.get_secret_value(), "real") as storage,
    ):
        task = asyncio.create_task(run(s, providers=[fake], now=lambda: OPEN_AT))

        async def two_bars():
            return await storage.count("bars") == 2

        await until(two_bars)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert (await bus.latest())[0].price == 101
        assert await storage.count("ticks") == 1


async def test_provider_trouble_is_visible_in_the_status(settings):
    s = settings()
    async with Bus.open(s.redis_url.get_secret_value(), "real") as bus:
        task = asyncio.create_task(run(s, providers=[Fake(error=ProviderError("Yahoo is not answering"))]))

        async def down():
            status = await bus.worker_status()
            return status and status.providers[0].state == "down" and status

        status = await until(down)
        assert status.providers[0].detail == "Yahoo is not answering"
        assert status.replay is None
        assert await bus.latest() == []
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
