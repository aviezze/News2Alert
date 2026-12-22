import asyncio

import pytest
from conftest import make_bar, make_quote

from news2alert.bus import Bus, WorkerStatus
from news2alert.models import ProviderStatus, Quality, Update


@pytest.fixture
async def bus(redis_url):
    async with Bus.open(redis_url, "real") as b:
        yield b


async def test_latest_quotes_are_kept(bus):
    await bus.publish(Update(quotes=[make_quote(price=100), make_quote("INFY", 50)]))
    await bus.publish(Update(quotes=[make_quote(price=101, minute=2)]))
    assert {q.symbol: q.price for q in await bus.latest()} == {"TCS": 101, "INFY": 50}


async def test_an_older_price_never_replaces_a_newer_one(bus, redis_url):
    await bus.publish(Update(quotes=[make_quote(price=101, minute=5)]))
    sent = await bus.publish(Update(quotes=[make_quote(price=90, minute=4)]))
    assert sent.quotes == []
    async with Bus.open(redis_url, "real") as restarted:
        await restarted.publish(Update(quotes=[make_quote(price=90, minute=4)]))
        assert (await restarted.latest())[0].price == 101


async def test_replay_may_jump_back_when_it_loops(redis_url):
    async with Bus.open(redis_url, "demo") as demo:
        await demo.publish(Update(quotes=[make_quote(price=101, minute=5, quality=Quality.DEMO)]))
        await demo.publish(Update(quotes=[make_quote(price=90, minute=1, quality=Quality.DEMO)]))
        assert (await demo.latest())[0].price == 90


async def test_namespaces_do_not_see_each_other(bus, redis_url):
    await bus.publish(Update(quotes=[make_quote()]))
    async with Bus.open(redis_url, "demo") as demo:
        assert await demo.latest() == []


async def test_wrong_quality_is_refused(bus):
    with pytest.raises(ValueError):
        await bus.publish(Update(quotes=[make_quote(quality=Quality.DEMO)]))


async def test_subscribers_receive_updates(bus):
    got = asyncio.create_task(anext(aiter(bus.subscribe())))
    await asyncio.sleep(0.1)
    await bus.publish(Update(quotes=[make_quote()], bars=[make_bar()]))
    assert await asyncio.wait_for(got, 2) == Update(quotes=[make_quote()])  # no page reads the minutes from here


async def test_worker_status_expires(bus):
    status = WorkerStatus(providers=[ProviderStatus(name="yfinance", quality=Quality.DELAYED, state="up")])
    assert await bus.worker_status() is None
    await bus.set_worker_status(status, ttl=1)
    assert (await bus.worker_status()).providers[0].name == "yfinance"
    await asyncio.sleep(1.2)
    assert await bus.worker_status() is None
