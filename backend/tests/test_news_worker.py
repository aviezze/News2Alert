import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from conftest import make_quote
from feed_server import Site

from news2alert.bus import Bus
from news2alert.config import Settings
from news2alert.models import Quality, Update
from news2alert.news.feeds import FeedSpec
from news2alert.news.store import NewsStore
from news2alert.news.worker import NewsDesk, run_news
from news2alert.storage import Storage

EVERY = 0.05


def now():
    return datetime.now(UTC)


async def until(check, seconds=5):
    async with asyncio.timeout(seconds):
        while not (result := await check()):
            await asyncio.sleep(0.02)
        return result


@pytest.fixture
def site():
    site = Site()
    yield site
    site.close()


def spec(site, name="paper", label="Paper", kind="news", market=False):
    return FeedSpec(name, label, site.url, kind, EVERY, 0.9, market=market)


@asynccontextmanager
async def desk(database_url, redis_url, feeds, tmp_path, posts_url=None, mode="real", **settings):
    s = Settings(
        _env_file=None, database_url=database_url, redis_url=redis_url, data_mode=mode, models_dir=str(tmp_path),
        download_models=False, bluesky=posts_url is not None, **settings,
    )  # fmt: skip
    async with Storage.open(database_url, mode) as storage, Bus.open(redis_url, mode) as bus:
        holder = NewsDesk()
        task = asyncio.create_task(
            run_news(s, feeds=feeds, posts_url=posts_url, posts_every=EVERY, status_every=0.05, desk=holder)
        )
        try:
            yield holder, NewsStore(storage), bus
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


async def test_a_new_story_reaches_the_page_channel(site, database_url, redis_url, tmp_path):
    async with desk(database_url, redis_url, [spec(site)], tmp_path) as (_, store, bus):
        await until(lambda: asyncio.sleep(0, site.requests))
        arrived = []

        async def listen():
            async for items in bus.subscribe_news():
                arrived.extend(items)

        listener = asyncio.create_task(listen())
        await asyncio.sleep(0.1)
        site.add("Infosys profit rises 12%", now())
        await until(lambda: asyncio.sleep(0, arrived))
        listener.cancel()
        [item] = arrived
        assert (item.symbols, item.tone, item.label, item.simulated) == (("INFY",), "BULLISH", "Paper", False)
        assert item == (await store.find(symbol="INFY"))[0]


async def test_polite_requests(site, database_url, redis_url, tmp_path):
    site.add("Infosys wins order", now())
    async with desk(database_url, redis_url, [spec(site)], tmp_path):
        await until(lambda: asyncio.sleep(0, len(site.requests) > 2))
    assert "If-None-Match" not in site.requests[0]
    assert "If-None-Match" in site.requests[-1]
    assert "News2Alert" in site.requests[0]["User-Agent"]


async def test_untracked_companies_are_left_out_unless_the_feed_is_about_the_market(
    site, database_url, redis_url, tmp_path
):
    site.add("Small bakery opens tenth store", now())
    async with desk(database_url, redis_url, [spec(site)], tmp_path) as (_, store, bus):
        await until(lambda: asyncio.sleep(0, len(site.requests) > 2))
        assert await store.count() == 0
    async with desk(database_url, redis_url, [spec(site, market=True)], tmp_path) as (_, store, bus):
        [item] = await until(store.find)
        assert item.market is True


async def test_one_broken_feed_does_not_stop_another(database_url, redis_url, tmp_path):
    good, bad = Site(), Site()
    good.add("TCS shares fall", now())
    bad.status = 403
    feeds = [spec(bad, "bad", "Bad"), spec(good, "good", "Good")]
    async with desk(database_url, redis_url, feeds, tmp_path) as (_, store, bus):
        await until(store.find)

        async def states():
            status = await bus.news_status()
            found = {s.name: s for s in status.sources} if status else {}
            return found if found.get("bad") and found["bad"].state == "down" and found["good"].items_today else None

        found = await until(states)
        assert found["good"].state == "up"
        assert "403" in found["bad"].detail
        bad.status = 200
        bad.body = b"<html>Please verify you are human</html>"
    good.close(), bad.close()


async def test_a_page_instead_of_a_feed_marks_the_source_down(site, database_url, redis_url, tmp_path):
    site.body = b"<html>hello</html>"
    async with desk(database_url, redis_url, [spec(site)], tmp_path) as (_, store, bus):

        async def down():
            status = await bus.news_status()
            return status and status.sources and status.sources[0].state == "down" and status.sources[0]

        assert "not a news feed" in (await until(down)).detail


async def test_the_same_story_from_two_papers_shows_once(database_url, redis_url, tmp_path):
    one, two = Site(), Site()
    one.add("Infosys wins $500 million deal from European bank", now())
    feeds = [spec(one, "one", "One"), spec(two, "two", "Two")]
    async with desk(database_url, redis_url, feeds, tmp_path) as (_, store, bus):
        await until(store.find)
        two.add("Infosys wins $500 million deal from a European bank", now())
        await until(lambda: also(store))
        assert await store.count() == 1
    async with desk(database_url, redis_url, feeds, tmp_path) as (_, store, bus):  # and after a restart
        await until(lambda: asyncio.sleep(0, len(two.requests) > 6))
        await asyncio.sleep(0.2)
        assert await store.count() == 1
        assert await also(store) == ("Two",)
    one.close(), two.close()


async def also(store):
    return (await store.find())[0].also


async def test_items_are_scored_again_when_a_better_model_arrives(site, database_url, redis_url, tmp_path):
    class Gloomy:
        def predict(self, texts):
            return np.tile([0.05, 0.9, 0.05], (len(texts), 1))

    site.add("Infosys profit rises", now())
    async with desk(database_url, redis_url, [spec(site)], tmp_path) as (holder, store, bus):
        [first] = await until(store.find)
        assert first.model == "words"
        holder.scorer.finbert = Gloomy()
        await holder.rescore()
        [second] = await store.find()
        assert (second.model, second.tone, second.seen_at) == ("finbert", "BEARISH", first.seen_at)


async def test_posts_are_searched_stored_and_flagged(database_url, redis_url, tmp_path):
    site = Site()
    post = {
        "uri": "at://did:plc:a/app.bsky.feed.post/1", "author": {"handle": "a.bsky.social", "labels": []},
        "record": {"text": "Reliance sure shot call, upper circuit tomorrow 🚀", "createdAt": now().isoformat()},
    }  # fmt: skip
    site.body = json.dumps({"posts": [post]}).encode()
    async with desk(database_url, redis_url, [], tmp_path, posts_url=site.url) as (_, store, bus):
        [item] = await until(store.find)
        assert (item.kind, item.symbols, item.tone) == ("social", ("RELIANCE",), "BULLISH")
        assert item.promo
        assert "q=" in site.requests[0]["path"]
    site.close()


async def test_demo_news_is_simulated_and_never_touches_the_network(site, database_url, redis_url, tmp_path):
    async with desk(database_url, redis_url, [spec(site)], tmp_path, mode="demo", demo_speed=3600) as (_, store, bus):
        await bus.publish(Update(quotes=[make_quote(quality=Quality.DEMO)]))
        items = await until(store.find)
        assert all(i.simulated and i.title.startswith("Simulated: ") for i in items)
        status = await until(bus.news_status)
        assert [s.name for s in status.sources] == ["demo"]
    assert site.requests == []


async def test_old_posts_are_erased(database_url, redis_url, tmp_path):
    from conftest import make_news

    async with Storage.open(database_url, "real") as storage:
        await NewsStore(storage).save([make_news("p", kind="social", published_at=now() - timedelta(hours=25))])
    async with desk(database_url, redis_url, [], tmp_path) as (_, store, bus):

        async def gone():
            return not await store.find()

        await until(gone)
