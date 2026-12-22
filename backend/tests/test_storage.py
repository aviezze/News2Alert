from datetime import timedelta

import asyncpg
import pytest
from conftest import OPEN_AT, make_bar, make_quote

from news2alert.models import Quality, Update
from news2alert.storage import Storage


@pytest.fixture
async def real(database_url):
    async with Storage.open(database_url, "real") as s:
        yield s


@pytest.fixture
async def demo(database_url):
    async with Storage.open(database_url, "demo") as s:
        yield s


async def closes(s, until_minute=999):
    got = await s.day_bars(["TCS"], "1m", OPEN_AT, OPEN_AT + timedelta(minutes=until_minute))
    return [b.close for b in got.get("TCS", [])]


async def test_bars_come_back_in_order(real):
    await real.write(Update(bars=[make_bar(minute=1, close=101), make_bar(minute=0, close=100)]))
    assert await closes(real) == [100, 101]


async def test_a_corrected_bar_replaces_the_first_version(real):
    await real.write(Update(bars=[make_bar(close=100)]))
    await real.write(Update(bars=[make_bar(close=105)]))
    assert await closes(real) == [105]


async def test_only_bars_that_have_closed_by_then(real):
    await real.write(Update(bars=[make_bar(minute=m) for m in range(5)]))
    assert len(await closes(real, until_minute=3)) == 3


async def test_the_same_tick_twice_is_stored_once(real):
    await real.write(Update(quotes=[make_quote()]))
    await real.write(Update(quotes=[make_quote()]))
    assert await real.count("ticks") == 1


async def test_real_tables_refuse_demo_rows(real):
    with pytest.raises(asyncpg.CheckViolationError):
        await real.write(Update(bars=[make_bar(quality=Quality.DEMO)]))
    with pytest.raises(asyncpg.CheckViolationError):
        await real.write(Update(quotes=[make_quote(quality=Quality.DEMO)]))
    assert await real.count("ticks") == await real.count("bars") == 0


async def test_demo_tables_refuse_real_rows(demo):
    with pytest.raises(asyncpg.CheckViolationError):
        await demo.write(Update(bars=[make_bar(quality=Quality.DELAYED)]))


async def test_a_failed_write_leaves_nothing_behind(real):
    with pytest.raises(asyncpg.CheckViolationError):
        await real.write(Update(quotes=[make_quote()], bars=[make_bar(quality=Quality.DEMO)]))
    assert await real.count("ticks") == 0


async def test_opening_twice_is_safe(database_url, real):
    await real.write(Update(bars=[make_bar()]))
    async with Storage.open(database_url, "real") as again:
        assert await closes(again) == [100]


async def test_only_demo_data_can_be_cleared(real, demo):
    await demo.write(Update(bars=[make_bar(quality=Quality.DEMO)]))
    await demo.clear()
    assert await demo.count("bars") == 0
    with pytest.raises(RuntimeError):
        await real.clear()


async def test_unknown_namespace_is_refused(database_url):
    with pytest.raises(ValueError):
        async with Storage.open(database_url, "real; DROP TABLE x"):
            pass
