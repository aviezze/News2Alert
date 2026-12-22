"""The impact rating decides which stories become alerts. The wording decides only while Gemini has not read a story."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from conftest import OPEN_AT, make_news
from test_api import running

from news2alert.config import Settings
from news2alert.news.models import NewsItem, Reading
from news2alert.news.store import NewsStore
from news2alert.radar.news import causes, read_news
from news2alert.radar.stories import StoryStore, find_stories
from news2alert.radar.worker import run_radar

NOW = OPEN_AT + timedelta(hours=1)
WAIT = timedelta(minutes=3)


def item(id, title, minutes=5, **kw) -> NewsItem:
    at = NOW - timedelta(minutes=minutes)
    return make_news(id, title=title, published_at=at, **({"seen_at": at} | kw))


def read(id, title, impact, tone="BEARISH", claim="report", reason="Why it matters.", **kw) -> NewsItem:
    reading = Reading(event="other", claim=claim, tone=tone, impact=impact, reason=reason)
    return item(id, title, readings={"TCS": reading}, **kw).about("TCS")


@pytest.mark.parametrize(("impact", "severity"), [(3, "HIGH"), (2, "MEDIUM")])
def test_a_plainly_worded_story_rings_when_its_impact_is_high(impact, severity):
    (alert,) = find_stories("TCS", [read("a", "TCS loses its largest client", impact)], NOW, [], [])
    assert (alert.severity, alert.direction, alert.reasons[0]) == (severity, -1, "Why it matters.")


@pytest.mark.parametrize("impact", [0, 1])
def test_strong_words_do_not_ring_when_the_impact_is_low(impact):
    assert find_stories("TCS", [read("a", "TCS holds a fraud awareness week", impact)], NOW, [], []) == []


def test_a_rumour_says_that_it_is_one_and_mixed_news_takes_no_side():
    (alert,) = find_stories(
        "TCS", [read("a", "TCS in talks to buy a rival, say sources", 2, "MIXED", "rumour")], NOW, [], []
    )
    assert alert.direction == 0 and alert.reasons[0] == "Unconfirmed report. Why it matters."


def test_a_reading_without_a_reason_still_says_what_kind_of_news_it_is():
    (alert,) = find_stories("TCS", [read("a", "TCS and its numbers", 2, reason="")], NOW, [], [])
    assert alert.reasons[0] == "Other news."


def test_an_unread_story_waits_a_little_and_then_its_words_decide():
    fresh, older = item("a", "TCS profit misses estimates", 1), item("b", "TCS profit misses estimates", 4)
    assert find_stories("TCS", [fresh], NOW, [], [], WAIT) == []
    assert [s.id for s in find_stories("TCS", [older], NOW, [], [], WAIT)] == ["TCS:b"]
    late = item("c", "TCS profit misses estimates", 60, seen_at=NOW)  # a filing that reached its feed an hour late
    assert find_stories("TCS", [late], NOW, [], [], WAIT) == []


def test_the_reasons_for_a_sudden_move_go_by_impact_too():
    items = [read("dull", "TCS fraud awareness week", 0), read("key", "TCS loses its largest client", 3, minutes=30)]
    (signal,) = [s for s in read_news(items, NOW, NOW - timedelta(hours=18), []) if s.kind == "headline"]
    assert "largest client" in signal.text and signal.direction == -1
    assert [n.id for n in causes(items, NOW, NOW - timedelta(hours=18))] == ["key", "dull"]


async def test_when_gemini_never_answers_the_alert_still_comes(database_url, redis_url):
    clock = [NOW]
    async with running(database_url, redis_url) as system:
        await NewsStore(system.storage).save([item("a", "TCS profit misses estimates", 0)])
        keys = dict(gemini_api_key="x", hosted=True)
        settings = Settings(_env_file=None, database_url=database_url, redis_url=redis_url, **keys)
        first = asyncio.create_task(anext(system.bus.subscribe_shocks()))
        await asyncio.sleep(0.1)
        job = asyncio.create_task(run_radar(settings, None, now=lambda: clock[0], every=0.05, symbols=["TCS"]))
        await asyncio.sleep(0.4)
        assert not first.done()  # it still waits for Gemini
        clock[0] += timedelta(minutes=4)
        assert (await asyncio.wait_for(first, 5)).stories[0].id == "TCS:a"
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)


async def test_nothing_is_called_unusual_before_there_is_news_to_compare_with(database_url, redis_url):
    """The Nifty Next 50 and the Nifty Midcap 100 joined later, so the site cannot know yet how often they are in the news."""
    moment = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)

    def told(symbol: str, id: str, ago: timedelta):
        return make_news(
            id, title=f"Something about {id}", symbols=(symbol,), published_at=moment - ago, seen_at=moment - ago
        )

    async with running(database_url, redis_url) as system:
        await NewsStore(system.storage).save(
            [told("TCS", "long ago", timedelta(days=9))]
            + [told(s, f"{s} {n}", timedelta(minutes=10 * n)) for s in ("TCS", "PAYTM") for n in range(1, 5)]
        )
        settings = Settings(_env_file=None, database_url=database_url, redis_url=redis_url)

        async def busy(now: datetime) -> set[str]:
            await system.storage.pool.execute("DELETE FROM real.stories")
            job = asyncio.create_task(run_radar(settings, None, now=lambda: now, every=0.05, symbols=["TCS", "PAYTM"]))
            await asyncio.sleep(0.6)
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
            return {s.symbol for s in await StoryStore(system.storage).recent(now - timedelta(days=1))}

        assert await busy(moment) == {"TCS"}
        await system.storage.pool.execute("UPDATE real.done SET at = at - interval '9 days'")
        assert await busy(moment) == {"TCS", "PAYTM"}  # nine days later it knows
