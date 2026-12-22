"""Gemini reads the headlines. Its answers are checked, and the word list does the work whenever it cannot be asked."""

import json
from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest
from conftest import make_news
from test_gemini import Google, gemini

from news2alert.bus import Bus
from news2alert.news.models import NewsItem, Tone
from news2alert.news.reader import Reader
from news2alert.news.store import NewsStore
from news2alert.news.worker import NewsDesk
from news2alert.storage import Storage

NOW = datetime(2026, 12, 22, 8, 30, tzinfo=UTC)


def said(id=1, share="TCS", **kw) -> dict:
    base = dict(id=id, share=share, about=True, event="results", claim="report", tone="negative", impact=1,
                reason="Profit fell short of forecasts.")  # fmt: skip
    return base | kw


def story(id="a", minutes=5, **kw) -> NewsItem:
    at = NOW - timedelta(minutes=minutes)
    return make_news(id, published_at=at, seen_at=at, model="words", **kw)


class Room:
    """A desk with stories on it, and Gemini to read them."""

    def __init__(self, g, storage, bus, google):
        self.google, self.store = google, NewsStore(storage)
        self.desk = NewsDesk()
        self.desk.store, self.desk.bus = self.store, bus
        self.reader = Reader(g, self.desk, now=lambda: NOW)

    async def all(self, **kw) -> dict[str, NewsItem]:
        return {n.id: n for n in await self.store.find(**kw)}

    def sent(self, n: int = -1) -> list[dict]:
        text = json.loads(self.google.asked[n].content)["contents"][0]["parts"][0]["text"]
        return [json.loads(line) for line in text.splitlines()]


@pytest.fixture
async def room(database_url, redis_url):
    google = Google()
    async with (
        gemini(database_url, redis_url, google, now=lambda: NOW) as g,
        Bus.open(redis_url, "real") as bus,
        Storage.open(database_url, "real") as storage,
    ):
        yield Room(g, storage, bus, google)


async def test_a_reading_replaces_the_word_lists_guess(room):
    await room.store.save([story("a", title="TCS Q3 profit rises, misses estimates", tone="BULLISH", score=0.4)])
    room.google.says = [[said(impact=1)]]
    assert await room.reader.step() is True
    item = (await room.all())["a"]
    assert (item.tone, item.model) == (Tone.BEARISH, "gemini") and item.score < 0
    reading = item.readings["TCS"]
    assert (reading.event, reading.claim, reading.impact, reading.agreed) == ("results", "report", 1, None)
    assert reading.reason == "Profit fell short of forecasts."
    assert room.sent() == [
        {"id": 1, "shares": {"TCS": "Tata Consultancy Services"}, "from": "news site", "headline": item.title}
    ]
    assert await room.reader.step() is False and len(room.google.asked) == 1  # read once


async def test_each_share_gets_its_own_reading_and_wrong_links_go(room):
    await room.store.save([
        story("a", title="Infosys wins a deal from TCS", symbols=("INFY", "TCS", "ITC")),
        story("b", title="Titan of industry dies", symbols=("TITAN",)),
        story("c", title="Trent Boult and the Nifty", symbols=("TRENT",), market=True),
    ])  # fmt: skip
    room.google.says = [[
        said(1, "INFY", tone="positive"), said(1, "TCS", tone="negative"), said(1, "ITC", about=False),
        said(2, "TITAN", about=False), said(3, "TRENT", about=False),
    ]]  # fmt: skip
    await room.reader.step()
    kept = await room.all()
    assert kept["a"].symbols == ("INFY", "TCS") and "b" not in kept and kept["c"].symbols == ()
    assert (kept["a"].tone, kept["a"].score) == (Tone.MIXED, 0)  # good for one, bad for the other
    by = await room.store.by_symbol(["INFY", "TCS", "ITC", "TITAN"], NOW - timedelta(days=1))
    assert by["INFY"][0].tone is Tone.BULLISH and by["TCS"][0].tone is Tone.BEARISH and set(by) == {"INFY", "TCS"}
    assert by["INFY"][0].reading.tone is Tone.BULLISH and kept["a"].reading is None


async def test_the_source_decides_what_is_official(room):
    await room.store.save([
        story("a", kind="filing", title="Tata Consultancy Services: Acquisition"),
        story("b", kind="news", title="TCS to buy a company", minutes=6),
    ])  # fmt: skip
    room.google.says = [[said(1, about=False, claim="rumour"), said(2, claim="official")]]
    await room.reader.step()
    kept = await room.all()
    assert kept["a"].symbols == ("TCS",) and kept["a"].readings["TCS"].claim == "official"  # NSE names the company
    assert kept["b"].readings["TCS"].claim == "report"


@pytest.mark.parametrize(
    ("second", "tone", "impact", "agreed"),
    [
        (dict(tone="negative", impact=2), "BEARISH", 2, True),
        (dict(tone="negative", impact=0), "BEARISH", 1, True),
        (dict(tone="positive", impact=3), "MIXED", 3, False),
        (dict(tone="negative", impact=3, about=False), "MIXED", 1, False),
        (503, "BEARISH", 3, None),  # nobody else to ask, so the first reading stands
    ],
)
async def test_important_news_is_read_twice(room, second, tone, impact, agreed):
    await room.store.save(
        [story("a", title="SEBI order against TCS"), story("b", title="TCS opens an office", minutes=6)]
    )
    again = [said(1, **second)] if isinstance(second, dict) else second
    room.google.says = [[said(1, impact=3), said(2, impact=0, tone="neutral")], again, *([503] if again == 503 else [])]
    await room.reader.step()
    reading = (await room.all())["a"].readings["TCS"]
    assert (reading.tone, reading.impact, reading.agreed) == (tone, impact, agreed)
    assert [s["headline"] for s in room.sent(1)] == ["SEBI order against TCS"] and room.google.models[:2] == [
        "one",
        "two",
    ]


async def test_answers_that_make_no_sense_are_not_used(room):
    await room.store.save([story("a", title="TCS wins an order")])
    for bad in (
        {"id": 9},
        {"share": "INFY"},
        {"impact": 7},
        {"tone": "great"},
        {"claim": "fact"},
        {"about": "yes, sort of"},
    ):
        room.google.says, room.reader.tries = [[said() | bad]], Counter()
        await room.reader.step()
        assert (await room.all())["a"].model == "words", bad


async def test_the_reason_is_plain_text_without_advice(room):
    await room.store.save([story("a", title="TCS wins an order"), story("b", title="TCS wins two orders", minutes=6)])
    room.google.says = [
        [said(1, reason="<img src=x onerror=alert(1)>Won\u202e a deal"), said(2, reason="Investors should buy now.")]
    ]
    await room.reader.step()
    kept = await room.all()
    assert kept["a"].readings["TCS"].reason == "Won a deal" and kept["b"].readings["TCS"].reason == ""


async def test_posts_paperwork_and_old_news_are_not_sent(room):
    await room.store.save([
        story("post", kind="social"), story("paper", kind="filing", routine="Trading window"), story("old", minutes=60 * 72),
        story("market", symbols=(), market=True),
    ])  # fmt: skip
    assert await room.reader.step() is False and room.google.asked == []


async def test_when_gemini_is_down_the_word_list_stays_and_the_story_is_read_later(room):
    await room.store.save([story("a", title="TCS wins an order", tone="BULLISH", score=0.4)])
    room.google.says = [503, 503]
    assert await room.reader.step() is False and room.reader.status.state == "resting"
    assert (await room.all())["a"].tone is Tone.BULLISH
    room.reader.gemini._rests.clear()
    room.google.says = [[said()]]
    assert await room.reader.step() is True and (await room.all())["a"].model == "gemini"
    assert room.reader.status.state == "up" and room.reader.status.limit == 400


async def test_one_unreadable_story_does_not_hold_up_the_others(room):
    await room.store.save(
        [story("a", title="TCS wins an order"), story("bad", title="Something odd about TCS", minutes=6)]
    )
    room.google.says = [[said(1)]]  # nothing about the second one
    await room.reader.step()
    assert (await room.all())["a"].model == "gemini"
    for _ in range(5):
        room.google.says = [[]]
        await room.reader.step()
        assert len(room.sent()) == 1
    assert len(room.google.asked) == 3  # given up after three tries
    await room.store.save([story("c", title="TCS wins again")])
    room.google.says = [[said(1)]]
    assert await room.reader.step() is True


async def test_big_batches_are_split(room):
    await room.store.save([story(f"n{n}", minutes=n, title=f"TCS story {n}") for n in range(11)])
    room.google.says = [[said(i + 1) for i in range(8)], [said(i + 1) for i in range(3)]]
    await room.reader.step()
    await room.reader.step()
    assert len(room.sent(0)) == 8 and len(room.sent(1)) == 3
    assert all(n.model == "gemini" for n in (await room.all()).values())


async def test_ordinary_stories_gather_for_one_question_and_important_ones_do_not_wait(room):
    """Gemini's free plan counts questions, and 200 companies are in the news all day."""
    just_now = 0.2  # minutes
    await room.store.save([story("a", just_now, title="TCS opens an office in Pune")])
    assert await room.reader.step() is False and room.google.asked == []

    room.google.says = [[said(1, reason="A new office.", event="other", tone="neutral", impact=0), said(2)]]
    await room.store.save([story("b", just_now, title="TCS profit misses estimates")])
    assert await room.reader.step() is True
    assert {line["headline"] for line in room.sent()} == {"TCS opens an office in Pune", "TCS profit misses estimates"}


async def test_an_ordinary_story_is_read_after_a_short_while(room):
    room.google.says = [[said(event="other", tone="neutral", impact=0)]]
    await room.store.save([story("a", 1.6, title="TCS opens an office in Pune")])
    assert await room.reader.step() is True


async def test_a_full_question_is_asked_at_once(room):
    room.google.says = [[said(n, event="other", tone="neutral", impact=0) for n in range(1, 9)]]
    await room.store.save([story(f"s{n}", 0.1, title=f"TCS opens office number {n}") for n in range(8)])
    assert await room.reader.step() is True
