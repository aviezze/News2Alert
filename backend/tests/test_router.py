import asyncio
from datetime import datetime, timedelta

import pytest

from news2alert.market.clock import IST
from news2alert.models import Quality, Quote, Update
from news2alert.providers.base import ProviderError, RateLimited
from news2alert.router import PriceRouter

START = datetime(2026, 12, 21, 11, 0, tzinfo=IST)


class Clock:
    """Time moves only when somebody sleeps."""

    def __init__(self, start=START):
        self.now, self.naps = start, []

    def __call__(self):
        return self.now

    async def sleep(self, seconds):
        self.naps.append(seconds)
        self.now += timedelta(seconds=seconds)
        await asyncio.sleep(0)


class Scripted:
    """Each connection plays the next script: prices to send, then an error, or silence."""

    def __init__(self, name, *scripts, quality=Quality.DELAYED, stall_after=0.05):
        self.name, self.quality, self.stall_after = name, quality, stall_after
        self.scripts, self.connections = list(scripts), 0

    async def stream(self, symbols):
        self.connections += 1
        script = self.scripts.pop(0) if self.scripts else ["silence"]
        for step in script:
            if step == "silence":
                await asyncio.sleep(60)
            elif isinstance(step, Exception):
                raise step
            else:
                yield Update(
                    quotes=[
                        Quote(
                            symbol="TCS",
                            price=step,
                            event_time=START,
                            received_time=START,
                            source=self.name,
                            quality=self.quality,
                        )
                    ]
                )


async def run(router, count):
    got = []
    async with asyncio.timeout(3):
        async for update in router.updates(["TCS"]):
            got.append((update.quotes[0].source, update.quotes[0].price))
            if len(got) == count:
                return got


def make(providers, clock):
    log = []

    async def record(statuses):
        log.append({s.name: s.state for s in statuses})

    return PriceRouter(providers, on_status=record, now=clock, sleep=clock.sleep), log


async def test_uses_the_first_provider_while_it_works():
    router, log = make([Scripted("a", [1, 2]), Scripted("b", [9])], Clock())
    assert await run(router, 2) == [("a", 1), ("a", 2)]
    assert log[-1] == {"a": "up", "b": "standby"}


async def test_falls_back_when_the_first_fails():
    router, log = make([Scripted("a", [1, ProviderError("gone")]), Scripted("b", [9])], Clock())
    assert await run(router, 2) == [("a", 1), ("b", 9)]
    assert log[-1] == {"a": "down", "b": "up"}


async def test_falls_back_when_the_first_goes_silent():
    router, log = make([Scripted("a", [1, "silence"]), Scripted("b", [9])], Clock())
    assert await run(router, 2) == [("a", 1), ("b", 9)]
    assert log[-1]["a"] == "down"


async def test_silence_is_normal_when_the_market_is_closed():
    night = Clock(START.replace(hour=22))
    router, _ = make([Scripted("a", [1, "silence"]), Scripted("b", [9])], night)
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.3):
            await run(router, 2)


async def test_an_unexpected_crash_counts_as_a_failure():
    router, _ = make([Scripted("a", [ValueError("bug")]), Scripted("b", [9])], Clock())
    assert await run(router, 1) == [("b", 9)]


async def test_returns_to_the_first_provider_after_its_wait():
    clock = Clock()
    a = Scripted("a", [ProviderError("blip")], [5])

    class Slow(Scripted):
        async def stream(self, symbols):
            async for update in super().stream(symbols):
                yield update
                await clock.sleep(10)

    b = Slow("b", [9, 9, 9, 9, 9, 9])
    router, _ = make([a, b], clock)
    got = await run(router, 4)
    assert got[0] == ("b", 9)
    assert got[-1] == ("a", 5)


async def test_waits_double_and_are_capped_when_nothing_works():
    clock = Clock()
    router, _ = make([Scripted("a", *[[ProviderError("no")]] * 9, [7])], clock)
    assert await run(router, 1) == [("a", 7)]
    assert clock.naps[:4] == [15, 30, 60, 120]
    assert max(clock.naps) == 900


async def test_rate_limit_waits_longer_and_says_so():
    clock = Clock()
    router, log = make([Scripted("a", [RateLimited("slow down")], [7])], clock)
    await run(router, 1)
    assert clock.naps == [120]
    assert {"a": "rate_limited"} in log


async def test_a_good_update_resets_the_wait():
    clock = Clock()
    fail = ProviderError("no")
    router, _ = make([Scripted("a", [fail], [fail], [1, fail], [2])], clock)
    await run(router, 2)
    assert clock.naps == [15, 30, 15]
