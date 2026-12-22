"""The morning and evening brief: what mattered, from stored news, once per part of a trading day."""

import asyncio
from datetime import date, datetime

import httpx
import pytest
from conftest import make_news
from test_accounts import ANA, BEN, join, visitor
from test_api import running
from test_gemini import Google, gemini
from test_radar_rumours import NOW as THEN
from test_radar_rumours import TALKS, filing, news, told

from news2alert.config import Settings
from news2alert.desk.brief import BriefStore, build, due, since, text, write_overview
from news2alert.desk.chats import Chats
from news2alert.desk.models import PhoneAlerts
from news2alert.desk.store import DeskStore
from news2alert.gemini import Gemini
from news2alert.market.clock import IST
from news2alert.news.dates import Event, EventStore
from news2alert.news.models import NewsItem, Reading
from news2alert.news.store import NewsStore
from news2alert.radar.worker import run_radar


def at(day, hour, minute=0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=IST)


MORNING = at(22, 8, 50)  # a Tuesday


def item(id, title, when, impact=None, tone="NEUTRAL", symbol="TCS", **kw) -> NewsItem:
    readings = {}
    if impact is not None:
        readings = {
            symbol: Reading(event="other", claim="report", tone=tone, impact=impact, reason=f"Why {id} matters.")
        }
    return make_news(id, title=title, published_at=when, seen_at=when, symbols=(symbol,), readings=readings, **kw)


@pytest.mark.parametrize(
    ("now", "part"),
    [
        (at(22, 8, 44), None), (at(22, 8, 45), "morning"), (at(22, 11, 59), "morning"), (at(22, 12, 1), None),
        (at(22, 16, 30), "evening"), (at(22, 22, 1), None), (at(25, 9), None), (at(26, 9), None),
    ],
)  # fmt: skip
def test_one_is_due_on_trading_days_only(now, part):
    assert due(now) == part


def test_the_morning_starts_where_the_last_evening_ended():
    assert since("morning", at(22, 8, 45)) == at(21, 16, 30)
    assert since("morning", at(28, 8, 45)) == at(24, 16, 30)  # over Christmas and the weekend
    assert since("evening", at(22, 16, 30)) == at(22, 8, 45)


def test_stories_are_ranked_by_impact_and_told_once():
    items = {
        "TCS": [item("big", "TCS loses its largest client", at(22, 7), 3, "BEARISH"),
                item("small", "TCS opens an office", at(22, 8), 0),
                item("old", "TCS story of yesterday morning", at(21, 9), 3)],
        "INFY": [item("order", "Infosys wins an order", at(21, 20), 2, "BULLISH", "INFY"),
                 item("again", "Infosys wins an order", at(21, 21), 2, "BULLISH", "INFY")],
        "ITC": [item("post", "ITC to the moon", at(22, 8), symbol="ITC", kind="social")],
    }  # fmt: skip
    brief = build("morning", MORNING, items, [], [])
    assert [(s.symbol, s.title) for s in brief.stories] == [
        ("TCS", "TCS loses its largest client"), ("INFY", "Infosys wins an order"), ("TCS", "TCS opens an office"),
    ]  # fmt: skip
    assert brief.stories[0].reason == "Why big matters." and brief.stories[0].impact == 3


def test_it_holds_new_rumours_answers_and_the_next_days():
    (open_,) = told([news("a", TALKS)])
    (denied,) = told([news("a", TALKS), filing("f", "Clarification on news item. We deny it")], [open_])
    results = Event(symbol="TCS", kind="results", day=date(2026, 12, 23), title="Results", url=None, filed_at=THEN)
    later = results.model_copy(update={"day": date(2027, 1, 15)})
    brief = build("evening", at(21, 16, 35), {}, [open_, denied], [results, later])
    assert [r.id for r in brief.rumours] == [open_.id] and [r.id for r in brief.answered] == [denied.id]
    assert [e.day for e in brief.dates] == [date(2026, 12, 23)]


def test_a_report_says_whether_the_company_has_answered():
    (open_,) = told([news("a", TALKS)])
    (denied,) = told([news("a", TALKS), filing("f", "Clarification on news item. We deny it")], [open_])
    notes = {}
    for rumour in (open_, denied):
        report = rumour.reports[0]
        story = item(report.id, report.title, at(21, 15), 2, symbol=rumour.symbol)
        brief = build("evening", at(21, 16, 35), {rumour.symbol: [story]}, [rumour], [])
        notes[rumour.status] = brief.stories[0].note
        assert text(brief, [], {}, None).count(report.title) == 1
        assert brief.stories[0].note in text(brief, [], {}, None)
    assert notes == {"UNCONFIRMED": "Not confirmed.", "DENIED": "The company denies this."}
    hearsay = item("h", "TCS head may leave, sources say", at(21, 15), 1)
    hearsay.readings["TCS"] = hearsay.readings["TCS"].model_copy(update={"claim": "rumour"})
    assert build("evening", at(21, 16, 35), {"TCS": [hearsay]}, [], []).stories[0].note == "Not confirmed."


def test_the_message_puts_the_readers_shares_first_and_has_no_price():
    items = {"TCS": [item("big", "TCS loses its largest client", at(22, 7), 3, "BEARISH")],
             "INFY": [item("order", "Infosys wins an order", at(21, 20), 1, "BULLISH", "INFY")]}  # fmt: skip
    brief = build("morning", MORNING, items, [], []).model_copy(update={"overview": "TCS lost a client."})
    said = text(brief, ["INFY"], {"TCS": "Tata Consultancy Services", "INFY": "Infosys"}, "https://n2a.example")
    assert said.index("Your shares") < said.index("Infosys wins an order") < said.index("Everything else")
    assert "TCS lost a client." in said and "Not investment advice" in said and "https://n2a.example/brief" in said
    assert "₹" not in said and "22 December, 8:50 am" in said and len(said) < 3800
    assert "Nothing important" in text(build("morning", MORNING, {}, [], []), [], {}, None)


async def test_it_is_built_once_kept_and_sent_to_those_who_want_it(database_url, redis_url, monkeypatch):
    google = Google([{"id": 1}], {"overview": "TCS lost its largest client."}, {"overview": "no"})
    monkeypatch.setattr(Gemini, "transport", httpx.MockTransport(google))
    keys = dict(gemini_api_key="k", gemini_model="one", gemini_second_model="two")
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana, visitor(system) as ben:
        system.now = MORNING
        await ana.post("/api/auth/sign-up", json=ANA)
        await join(system, ben, BEN)
        for account, chat in ((1, 555), (2, 556)):
            await Chats(system.storage).connect(account, chat, "x")
        await DeskStore(system.storage).change(lambda d: setattr(d, "phone", PhoneAlerts(brief=False)), 1)
        await NewsStore(system.storage).save([item("big", "TCS loses its largest client", at(22, 7), 3, "BEARISH")])
        results = Event(
            symbol="TCS", kind="results", day=date(2026, 12, 23), title="Results", url=None, filed_at=MORNING
        )
        await EventStore(system.storage).save([results])
        settings = Settings(_env_file=None, database_url=database_url, redis_url=redis_url, **keys)
        google.says = [{"overview": "TCS lost its largest client."}]
        for _ in range(2):  # a restart changes nothing
            job = asyncio.create_task(run_radar(settings, None, now=lambda: MORNING, every=0.05, symbols=["TCS"]))
            await asyncio.sleep(0.8)
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
        (kept,) = (await ben.get("/api/briefs")).json()
        assert kept["part"] == "morning" and kept["overview"] == "TCS lost its largest client."
        assert kept["stories"][0]["title"] == "TCS loses its largest client" and kept["dates"][0]["kind"] == "results"
        sent = []
        while message := await system.bus.next_message(wait=0.05):
            sent.append((message.account, message.text))
        briefs = [(account, words) for account, words in sent if "Morning brief" in words]
        assert [account for account, _ in briefs] == [2]
        asked = [r for r in google.asked if "overview" in r.content.decode()]
        assert len(asked) == 1 and "ben@example.com" not in asked[0].content.decode()


@pytest.mark.parametrize("bad", ["You should buy TCS now.", "TCS lost 40% of its sales.", ""])
async def test_an_overview_with_advice_or_new_numbers_is_left_out(database_url, redis_url, bad):
    brief = build("morning", MORNING, {"TCS": [item("a", "TCS loses a client", at(22, 7), 3)]}, [], [])
    async with gemini(database_url, redis_url, Google({"overview": bad}, {"overview": bad})) as g:
        assert await write_overview(g, brief) == ""
    async with gemini(database_url, redis_url, Google(503, 503)) as g:
        assert await write_overview(g, brief) == ""


async def test_a_brief_missed_while_the_site_slept_is_shown_but_not_sent(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana:
        late = at(22, 11, 30)
        system.now = late
        await ana.post("/api/auth/sign-up", json=ANA)
        await Chats(system.storage).connect(1, 555, "Ana")
        await NewsStore(system.storage).save([item("big", "TCS loses its largest client", at(22, 7))])
        settings = Settings(_env_file=None, database_url=database_url, redis_url=redis_url)
        job = asyncio.create_task(run_radar(settings, None, now=lambda: late, every=0.05, symbols=["TCS"]))
        store = BriefStore(system.storage)
        for _ in range(60):
            if await store.recent():
                break
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.2)
        assert len(await store.recent()) == 1 and await system.bus.next_message(wait=0.1) is None
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
