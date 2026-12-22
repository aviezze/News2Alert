"""A report from unnamed sources stays UNCONFIRMED until the company answers at the exchange."""

import asyncio
from datetime import timedelta

import pytest
from conftest import OPEN_AT, make_news
from test_accounts import ANA, BEN, join, visitor
from test_api import running

from news2alert.config import Settings
from news2alert.news.models import NewsItem, Reading
from news2alert.news.store import NewsStore
from news2alert.radar.rumours import Rumour, RumourStore, Status, trace, words
from news2alert.radar.worker import run_radar

NOW = OPEN_AT + timedelta(hours=5)
TALKS = "Tata Steel in talks to buy stake in Bhushan Power, say sources"


def news(id, title, hours=4.0, **kw) -> NewsItem:
    at = NOW - timedelta(hours=hours)
    return make_news(id, title=title, published_at=at, seen_at=at, symbols=("TATASTEEL",), **kw)


def filing(id, text, hours=1.0) -> NewsItem:
    return news(id, f"Tata Steel: {text}", hours, kind="filing", source="nse", label="NSE filing")


def read(item: NewsItem, claim, event="deal", impact=2) -> NewsItem:
    reading = Reading(event=event, claim=claim, tone="NEUTRAL", impact=impact, reason="")
    return item.model_copy(update={"readings": {"TATASTEEL": reading}}).about("TATASTEEL")


def told(items, known=(), now=NOW, **kw) -> list[Rumour]:
    return trace("TATASTEEL", list(items), list(known), now, **kw)[0]


def test_a_report_from_sources_opens_a_rumour_and_more_reports_join_it():
    (one,) = told([news("a", TALKS)])
    assert (one.status, one.topic, one.started_at) == (
        Status.UNCONFIRMED,
        "Takeover or merger",
        NOW - timedelta(hours=4),
    )
    (two,) = told([news("a", TALKS), news("b", "Tata Steel likely to acquire Bhushan Power: report", 2)], [one])
    assert two.id == one.id and [r.id for r in two.reports] == ["a", "b"]
    assert told([news("a", TALKS), news("b", "Tata Steel likely to acquire Bhushan Power: report", 2)], [two]) == []


@pytest.mark.parametrize(
    "item",
    [
        news("a", "Tata Steel acquires Bhushan Power"),  # a fact, not a rumour
        news("a", "Tata Steel likely to gain from lower coal prices, say analysts"),  # no deal in it
        news("a", TALKS, kind="social"),  # posts by people never open one
        read(news("a", TALKS), "report"),  # Gemini took it for a fact
        news("a", "Tata Steel denies it is in talks to buy a stake in Bhushan Power"),
    ],
)
def test_what_is_not_a_rumour(item):
    assert told([item]) == []


def test_geminis_reading_finds_rumours_that_the_words_miss():
    (one,) = told([read(news("a", "Tata Steel weighs options for its UK arm"), "rumour", "stake")])
    assert one.topic == "Stake sale"
    assert (
        told([read(news("a", "Tata Steel may see a better quarter"), "rumour", "results")]) == []
    )  # nothing to confirm


def test_news_that_follows_a_filing_is_no_rumour():
    known = filing("f", "Acquisition", hours=10)
    assert told([known, news("a", "Tata Steel set to acquire Bhushan Power")]) == []


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("Rumour Verification - Regulation 30(11). The news is factually incorrect and we deny it", Status.DENIED),
        ("Clarification on news item. There is no such proposal", Status.DENIED),
        ("Clarification on news item. We confirm that no such proposal exists", Status.DENIED),
        ("Rumour Verification - Regulation 30(11). The Company confirms the discussions", Status.CONFIRMED),
        ("Rumour Verification - Regulation 30(11)", Status.CLARIFIED),
        ("General Updates. Signed a share purchase agreement for Bhushan Power and Steel", Status.CONFIRMED),
        ("Acquisition", Status.CLARIFIED),  # same subject, but it could be another deal
    ],
)
def test_the_companys_filing_settles_it(text, status):
    (open_,) = told([news("a", TALKS)])
    (settled,) = told([news("a", TALKS), filing("f", text)], [open_])
    assert settled.status is status and settled.answer.id == "f" and settled.changed_at == NOW - timedelta(hours=1)
    assert told([news("a", TALKS), filing("f", text)], [settled]) == []


def test_the_exchange_asking_and_unrelated_filings_settle_nothing():
    (open_,) = told([news("a", TALKS)])
    question = filing(
        "q", "News Verification. The Exchange has sought clarification from Tata Steel. The response is awaited"
    )
    (asked,) = told([news("a", TALKS), question], [open_])
    assert asked.status is Status.UNCONFIRMED and asked.asked.id == "q" and asked.answer is None
    for other in ("Board Meeting Intimation. Financial results", "Change in Directors/KMP/SMP/Auditor/RTA"):
        assert told([news("a", TALKS), filing("x", other)], [open_]) == []
    before = filing("old", "Rumour Verification - Regulation 30(11)", hours=30)
    assert told([news("a", TALKS), before], [open_]) == []  # it answered something else


def test_an_answer_settles_only_what_it_is_about():
    talks, quits = news("a", TALKS), news("b", "Tata Steel CEO likely to step down, sources say", 3)
    both = told([talks, quits])
    assert {r.topic for r in both} == {"Takeover or merger", "Change at the top"}
    answer = filing("f", "Clarification on news item on the acquisition of Bhushan Power. It is speculative")
    (settled,) = told([talks, quits, answer], both)
    assert (settled.topic, settled.status) == ("Takeover or merger", Status.DENIED)


def test_a_settled_story_is_not_opened_again_by_late_reports():
    (open_,) = told([news("a", TALKS)])
    items = [news("a", TALKS), filing("f", "Clarification on news item. We deny it")]
    (settled,) = told(items, [open_])
    assert told([*items, news("late", "Tata Steel in talks for Bhushan Power, sources say", 0.5)], [settled]) == []


def test_after_thirty_days_without_an_answer():
    (open_,) = told([news("a", TALKS)])
    (over,) = told([], [open_], now=NOW + timedelta(days=30))
    assert over.status is Status.NO_ANSWER


def test_a_rumour_goes_when_gemini_later_reads_its_reports_as_facts():
    (open_,) = told([news("a", TALKS)])
    assert trace("TATASTEEL", [read(news("a", TALKS), "report")], [open_], NOW) == ([], [open_.id])


def test_an_unread_report_waits_for_gemini():
    assert told([news("a", TALKS, hours=0.01)], wait=timedelta(minutes=3)) == []


def test_the_words_never_claim_more_than_is_known():
    (open_,) = told([news("a", TALKS)])
    for text, phrase in (("We deny it", "denies"), ("Rumour Verification - Regulation 30(11)", "has answered")):
        (settled,) = told([news("a", TALKS), filing("f", f"Clarification on news item. {text}")], [open_])
        assert phrase in words(settled) and TALKS in words(settled)


async def test_rumours_are_kept_shown_and_their_answer_rings(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana, visitor(system) as ben:
        system.now = NOW
        await ana.post("/api/auth/sign-up", json=ANA)
        await join(system, ben, BEN)
        store = NewsStore(system.storage)
        await store.save([news("a", TALKS, hours=1)])
        settings = Settings(_env_file=None, database_url=database_url, redis_url=redis_url)
        job = asyncio.create_task(run_radar(settings, None, now=lambda: NOW, every=0.05, symbols=["TATASTEEL"]))
        for _ in range(100):
            if found := (await ben.get("/api/rumours")).json():
                break
            await asyncio.sleep(0.03)
        assert found[0]["status"] == "UNCONFIRMED" and found[0]["reports"][0]["title"] == TALKS
        first = asyncio.create_task(anext(system.bus.subscribe_shocks()))
        await asyncio.sleep(0.1)
        await store.save([filing("f", "Clarification on news item. We deny it", hours=0.1)])
        alert = (await asyncio.wait_for(first, 5)).stories[0]
        assert alert.symbol == "TATASTEEL" and "denies" in alert.reasons[0] and alert.label == "NSE filing"
        assert (await ben.get("/api/rumours?symbol=TATASTEEL")).json()[0]["status"] == "DENIED"
        assert (await ben.get("/api/rumours?symbol=TCS")).json() == []
        await asyncio.sleep(0.3)
        assert len([s for s in (await ben.get("/api/stories")).json() if "denies" in s["reasons"][0]]) == 1
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)


async def test_visitors_do_not_see_a_rumour_from_a_hidden_source(database_url, redis_url):
    hide = dict(sign_in=True, visitors_hide="Business Standard")
    async with running(database_url, redis_url, **hide) as system, visitor(system) as ana, visitor(system) as ben:
        system.now = NOW
        await ana.post("/api/auth/sign-up", json=ANA)
        await join(system, ben, BEN)
        await RumourStore(system.storage).save(told([news("a", TALKS)]))
        assert len((await ana.get("/api/rumours")).json()) == 1 and (await ben.get("/api/rumours")).json() == []
