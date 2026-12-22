"""The Lag Lab's second part: who had a story first, how long the others took, and what the price did around it."""

from datetime import timedelta

from conftest import OPEN_AT, make_bar, make_news
from test_accounts import ANA, BEN, join, visitor
from test_api import running

from news2alert.desk.lab import first_reports
from news2alert.models import Bar, Update
from news2alert.news.models import NewsItem
from news2alert.news.store import NewsStore

T0 = OPEN_AT + timedelta(hours=2)


def item(id, title, minutes=0.0, label="Business Standard", kind="news", late=1.0, **kw) -> NewsItem:
    at = T0 + timedelta(minutes=minutes)
    return make_news(
        id, title=title, label=label, kind=kind, published_at=at, seen_at=at + timedelta(minutes=late), **kw
    )


def bars(*closes) -> list[tuple]:
    """Quarter-hours from an hour before the story: start, open, close, volume."""
    start = T0 - timedelta(hours=1)
    return [(start + timedelta(minutes=15 * n), c, c, 1) for n, c in enumerate(closes)]


FILED = item("f", "TCS: Acquisition. Agreement to acquire Coastal Cloud", 0, "NSE filing", "filing")
WRITTEN = item("n", "TCS to acquire Coastal Cloud for $700 million", 12)
POSTED = item("p", "TCS acquisition of Coastal Cloud, big if true", 40, "Bluesky", "social")


def test_one_story_told_by_several_sources():
    found = first_reports({"TCS": [WRITTEN, POSTED, FILED]}, {})
    (story,) = found.stories
    assert [(s.label, s.minutes) for s in story.sources] == [
        ("NSE filing", 0),
        ("Business Standard", 12),
        ("Bluesky", 40),
    ]
    assert story.symbol == "TCS" and story.topic == "Takeover or merger" and story.moves is None
    by = {s.label: s for s in found.sources}
    assert (by["NSE filing"].stories, by["NSE filing"].first, by["NSE filing"].behind) == (1, 1, 0)
    assert (by["Business Standard"].first, by["Business Standard"].behind) == (0, 12)


def test_a_story_from_one_source_or_far_apart_does_not_count():
    twice = [WRITTEN, item("m", "TCS acquires Coastal Cloud, a closer look", 30)]
    assert first_reports({"TCS": twice}, {}).stories == []
    assert first_reports({"TCS": [FILED, item("late", "TCS acquires another company", 60 * 13)]}, {}).stories == []
    assert first_reports({"TCS": [FILED, item("other", "TCS CEO resigns", 5)]}, {}).stories == []  # something else


def test_stories_that_reached_the_app_hours_late_are_left_out():
    slow = item("n", WRITTEN.title, 12, late=7 * 60)
    assert first_reports({"TCS": [FILED, slow]}, {}).stories == []


def test_a_second_paper_with_the_same_headline_counts_with_its_own_time():
    twin = WRITTEN.model_copy(update={"also": ("Mint",), "also_at": (WRITTEN.published_at + timedelta(minutes=9),)})
    (story,) = first_reports({"TCS": [twin]}, {}).stories
    assert [(s.label, s.minutes) for s in story.sources] == [("Business Standard", 0), ("Mint", 9)]


def test_what_the_price_did_before_and_after():
    prices = {"TCS": bars(98, 98, 99, 99, 100, 101, 101, 102, 103)}
    (story,) = first_reports({"TCS": [FILED, WRITTEN]}, prices).stories
    assert story.moves.before == round(100 * (99 / 98 - 1), 2)  # the half hour up to the story
    assert story.moves.quarter == round(100 * (100 / 99 - 1), 2) and story.moves.hour == round(100 * (102 / 99 - 1), 2)
    assert (
        first_reports({"TCS": [FILED, WRITTEN]}, {"TCS": bars(98, 98)}).stories[0].moves is None
    )  # no price at that time


async def test_only_the_owner_sees_the_lab(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana, visitor(system) as ben:
        system.now = T0 + timedelta(hours=5)
        await ana.post("/api/auth/sign-up", json=ANA)
        await join(system, ben, BEN)
        store = NewsStore(system.storage)
        await store.save([FILED, WRITTEN])
        await store.add_source("n", "Mint", T0 + timedelta(minutes=20))
        start = T0 - timedelta(hours=1)
        quarter = [Bar(**{**make_bar(close=100 + n).model_dump(), "interval": "15m", "ts": start + timedelta(minutes=15 * n)})
                   for n in range(9)]  # fmt: skip
        await system.storage.write(Update(bars=quarter))
        found = (await ana.get("/api/lab/first")).json()
        assert [s["label"] for s in found["stories"][0]["sources"]] == ["NSE filing", "Business Standard", "Mint"]
        assert found["stories"][0]["moves"]["quarter"] > 0
        assert (await ben.get("/api/lab/first")).status_code == 403
