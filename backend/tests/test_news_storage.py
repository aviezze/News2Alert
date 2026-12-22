from datetime import timedelta

import asyncpg
import pytest
from conftest import OPEN_AT, make_news

from news2alert.news.store import NewsStore
from news2alert.storage import Storage


@pytest.fixture
async def store(database_url):
    async with Storage.open(database_url, "real") as storage:
        yield NewsStore(storage)


async def test_saves_and_finds_by_company_newest_first(store):
    await store.save([
        make_news("a", published_at=OPEN_AT),
        make_news("b", published_at=OPEN_AT + timedelta(minutes=5), symbols=("TCS", "INFY")),
        make_news("c", symbols=(), market=True),
    ])  # fmt: skip
    assert [n.id for n in await store.find(symbol="TCS")] == ["b", "a"]
    assert [n.id for n in await store.find(symbol="INFY")] == ["b"]
    assert [n.id for n in await store.find(market=True)] == ["c"]
    assert len(await store.find()) == 3
    assert (await store.find(symbol="INFY"))[0] == make_news(
        "b", published_at=OPEN_AT + timedelta(minutes=5), symbols=("TCS", "INFY")
    )


async def test_paging_and_kinds(store):
    await store.save([make_news(str(i), published_at=OPEN_AT + timedelta(minutes=i)) for i in range(5)])
    await store.save([make_news("post", kind="social")])
    first = await store.find(limit=2, kind="news")
    assert [n.id for n in first] == ["4", "3"]
    assert [n.id for n in await store.find(limit=2, kind="news", before=first[-1].published_at)] == ["2", "1"]


async def test_known_ids(store):
    await store.save([make_news("a")])
    assert await store.known(["a", "z"]) == {"a"}


async def test_saving_again_updates_the_score_and_keeps_the_first_time_seen(store):
    await store.save([make_news("a", model="words")])
    await store.save([make_news("a", model="finbert", tone="BULLISH", seen_at=OPEN_AT + timedelta(hours=2))])
    [item] = await store.find()
    assert (item.model, item.tone, item.seen_at) == ("finbert", "BULLISH", OPEN_AT)


async def test_a_second_source_is_noted_once(store):
    await store.save([make_news("a")])
    assert (await store.add_source("a", "Other Paper", OPEN_AT)).also == ("Other Paper",)
    assert await store.add_source("a", "Other Paper", OPEN_AT) is None
    assert await store.add_source("a", "Business Standard", OPEN_AT) is None


async def test_real_and_simulated_news_cannot_mix(store, database_url):
    with pytest.raises(asyncpg.CheckViolationError):
        await store.save([make_news("fake", simulated=True)])
    async with Storage.open(database_url, "demo") as demo:
        with pytest.raises(asyncpg.CheckViolationError):
            await NewsStore(demo).save([make_news("real")])


async def test_text_of_old_posts_is_erased_but_scores_stay(store):
    await store.save([
        make_news("old", kind="social", published_at=OPEN_AT - timedelta(hours=30), author="@x", tone="BULLISH"),
        make_news("new", kind="social"),
        make_news("paper", published_at=OPEN_AT - timedelta(hours=30)),
    ])  # fmt: skip
    assert await store.erase_posts(OPEN_AT - timedelta(hours=24)) == 1
    assert await store.erase_posts(OPEN_AT - timedelta(hours=24)) == 0
    assert {n.id for n in await store.find()} == {"new", "paper"}
    assert await store.count() == 3


async def test_awaiting_a_better_model(store):
    await store.save([make_news("a", model="words"), make_news("b"), make_news("c", kind="social", model="words")])
    assert [n.id for n in await store.scored_by({"words", "small"}, ("news",), OPEN_AT - timedelta(days=1))] == ["a"]
