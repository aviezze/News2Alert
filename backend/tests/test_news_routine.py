"""Filings that say nothing new. The examples are what NSE listed on 22 December 2026, as the app stores them."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import OPEN_AT, make_news
from test_api import running

from news2alert.news.dates import EventStore
from news2alert.news.feeds import SOURCES, parse_feed
from news2alert.news.memory import NewsInMemory
from news2alert.news.routine import routine
from news2alert.news.store import NewsStore
from news2alert.news.worker import NewsDesk

PAPERWORK = [
    ("Hindalco Industries: Trading Window-XBRL. Closure of Trading Window", "Trading window"),
    ("ICICI Bank: Trading Window closure pursuant to SEBI (Prohibition of Insider Trading) Regulations, 2015", "Trading window"),
    ("Hindalco Industries: Loss of Share Certificates", "Share certificates"),
    ("Asian Paints: Issue of duplicate share certificate", "Share certificates"),
    ("Axis Bank: ESOP/ESOS/ESPS. Allotment of 228556 Shares", "Employee shares"),
    ("ICICI Bank: ESOP/ESOS/ESPS. Allotment of 575625 Shares", "Employee shares"),
    ("Axis Bank: Alteration Of Capital and Fund Raising-XBRL. Allotment of Securities", "Copy for computers"),
    ("Jio Financial Services: Acquisition (including agreement to acquire)-XBRL", "Copy for computers"),
    ("Axis Bank: Confirmation of Redemption/Payment of Interest and Principal", "Bond paperwork"),
    ("Grasim Industries: Intimation under Regulation 50(1)", "Bond paperwork"),
    ("NTPC: Record Date Updates", "Bond paperwork"),
    ("Cipla: Copy of Newspaper Publication. Unaudited financial results", "Newspaper copy"),
    ("Titan Company: Analysts/Institutional Investor Meet/Con. Call Updates. Schedule of meet", "Investor meeting"),
    ("Trent: Investor Presentation", "Investor meeting"),
    ("ITC: Shareholders meeting. Srutinizers report of Postal Ballot and voting results", "Shareholder meeting"),
    ("Sun Pharmaceutical: Address change. Change in Registered Office of the company within same city", "Company details"),
]  # fmt: skip
NEWS = [
    "Maruti Suzuki: Disruption of Operations. Fire incident at one of the Company suppliers",
    "Grasim Industries: General Updates. Completion of acquisition of Solenergi Power Private Limited by a Subsidiary",
    "Larsen & Toubro: Acquisition",
    "InterGlobe Aviation: Action(s) taken or orders passed",
    "Coal India: Change in Directors/KMP/SMP/Auditor/RTA",
    "Grasim Industries: Board Meeting Intimation. Board Meeting to be held on 25-Dec-2026 to consider Fund raising",
    "ICICI Bank: Outcome of Board Meeting. Unaudited results and closure of the trading window",
    "Tata Steel: Rumour Verification - Regulation 30(11)",
    "Can Fin Homes: Record Date. Record date for the purpose of Dividend is 29-Dec-2026",
    "Bharti Airtel: Press Release dated December 22, 2026, titled \"Airtel launches virtual IPTV service\"",
    "Wipro: Sale or disposal of unit(s)/division(s)/subsidiary",
    "HDFC Bank: Notice of Postal Ballot for approval of the Scheme of Amalgamation",
]  # fmt: skip


@pytest.mark.parametrize(("title", "kind"), PAPERWORK)
def test_paperwork_is_named(title, kind):
    assert routine(title) == kind


@pytest.mark.parametrize("title", NEWS)
def test_filings_with_something_new_are_never_hidden(title):
    assert routine(title) == ""


def test_only_filings_are_judged_and_the_exchanges_own_subject_counts():
    nse = next(s for s in SOURCES if s.name == "nse")
    feed = """<rss version="2.0"><channel><title>NSE</title><item><title>Hindalco Industries Limited</title>
      <link>https://nsearchives.nseindia.com/a.xml</link>
      <description>HINDALCO INDUSTRIES LIMITED has informed the Exchange about
        Closure of Trading Window |SUBJECT: Trading Window-XBRL</description>
      <pubDate>22-Dec-2026 17:32:00</pubDate></item></channel></rss>"""
    item = parse_feed(feed.encode(), nse, OPEN_AT.replace(day=22, hour=18))[0]
    assert routine(item.title) == "Trading window"


async def test_paperwork_counts_neither_in_the_tone_nor_as_many_stories(database_url, redis_url, monkeypatch):
    async with running(database_url, redis_url) as system:
        papers = [make_news(f"f{n}", kind="filing", routine="Trading window", title=f"Window {n}") for n in range(6)]
        await NewsStore(system.storage).save([*papers, make_news("real")])
        monkeypatch.setattr("news2alert.news.memory.DAYS", datetime.now(UTC) - OPEN_AT + timedelta(days=1))
        monkeypatch.setattr(NewsInMemory, "_shelves", {})
        for store in (NewsStore(system.storage), NewsInMemory(system.storage)):
            found = await store.by_symbol(["TCS"], OPEN_AT - timedelta(hours=1))
            assert [n.id for n in found["TCS"]] == ["real"]


async def test_the_list_leaves_paperwork_out_unless_asked(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        store = NewsStore(system.storage)
        await store.save([make_news("a", kind="filing", routine="Trading window"), make_news("b", kind="filing")])

        async def ids(query=""):
            return {n["id"] for n in (await system.http.get(f"/api/news?symbol=TCS{query}")).json()}

        assert await ids() == {"b"} and await ids("&routine=true") == {"a", "b"}


async def test_filings_from_an_older_version_are_sorted_once_and_page_by_page(database_url, redis_url, monkeypatch):
    monkeypatch.setattr("news2alert.news.worker.PAGE_OF_FILINGS", 2)
    now = datetime.now(UTC)
    day = (now + timedelta(days=20)).date()

    def old(id, title, days, **kw):
        return make_news(id, **(dict(kind="filing", title=title, published_at=now - timedelta(days=days)) | kw))

    async with running(database_url, redis_url) as system:
        desk = NewsDesk()
        desk.store, desk.events = NewsStore(system.storage), EventStore(system.storage)
        meets = "TCS: Board Meeting Intimation. Board Meeting to be held on {} to consider the financial results"
        await desk.store.save([
            old("a", "Hindalco Industries: Loss of Share Certificates", 3),
            old("b", "Trading window closes", 3, kind="news"),
            old("c", meets.format(f"{day:%d-%b-%Y}") + ". The meeting has been re-scheduled", 4),  # newer than d
            old("d", meets.format(f"{day - timedelta(days=5):%d-%b-%Y}"), 9),
            *(old(f"e{n}", f"Axis Bank: ESOP/ESOS/ESPS. Allotment of {n} Shares", 5) for n in range(4)),  # one moment
        ])  # fmt: skip
        await desk.look_back()
        kept = {n.id: n.routine for n in await desk.store.find(routine=True)}
        assert kept == {"a": "Share certificates", "b": "", "c": "", "d": ""} | {
            f"e{n}": "Employee shares" for n in range(4)
        }
        assert [e.day for e in await desk.events.between(now.date(), day)] == [day]

        await desk.store.save([old("late", "Trent: Loss of Share Certificates", 2)])
        await desk.look_back()  # a restart must not read everything again
        assert {n.id: n.routine for n in await desk.store.find(routine=True)}["late"] == ""
