# ruff: noqa: E501 - the samples stay as the exchange wrote them
"""Results days and other dates, from the exchange's own feeds. The samples are from NSE on 22 December 2026."""

from datetime import date, datetime, timedelta

import pytest
from conftest import make_news
from feed_server import Site
from test_accounts import ANA, BEN, join, visitor
from test_api import running

from news2alert.market.clock import IST
from news2alert.news.dates import DATE_FEEDS, Event, EventStore, from_filing, parse_dates, tidy

NOW = datetime(2026, 12, 22, 20, 0, tzinfo=IST)
FILES = "https://nsearchives.nseindia.com/corporate"
MEETINGS = [
    ("Dr. Reddy's Laboratories Limited", f"{FILES}/xbrl/PRIOR_INTIMATION_251.xml", "Board Meeting Intimation |Meeting Date: 21-Jan-2027", "22-Dec-2026 17:59:50"),
    ("Dr. Reddy's Laboratories Limited", f"{FILES}/DRREDDY_22122026173521.pdf", "Financial Results |Meeting Date: 21-Jan-2027", "22-Dec-2026 17:35:46"),
    ("Mahindra & Mahindra Limited", f"{FILES}/MM_22122026.pdf", "Financial Results/Other business matters |Meeting Date: 02-Feb-2027", "22-Dec-2026 11:41:00"),
    ("Grasim Industries Limited", f"{FILES}/xbrl/PRIOR_INTIMATION_9.xml", "GRASIM INDUSTRIES LIMITED has informed the Exchange about Board Meeting to be held on 25-Dec-2026 to consider Fund raising. |Meeting Date: 25-Dec-2026", "22-Dec-2026 17:14:00"),
    ("Goyal Salt Limited", f"{FILES}/GOYAL.pdf", "To consider other business matters |Meeting Date: 26-Dec-2026", "22-Dec-2026 16:24:00"),
]  # fmt: skip
ACTIONS = [
    ("Titan Company Limited - Ex-Date: 23-Dec-2026 \n", "https://www.nseindia.com/companies-listing/corporate-filings-actions",
     "SERIES:EQ |PURPOSE:FACE VALUE SPLIT (SUB-DIVISION) - FROM RS 10/- PER SHARE TO RS 2/- PER SHARE |FACE VALUE:10 |RECORD DATE:23-Dec-2026 |BOOK CLOSURE START DATE:- |BOOK CLOSURE END DATE:-", "22-Dec-2026 06:12:14"),
    ("Coal India Limited - Ex-Date: 24-Dec-2026 \n", "https://www.nseindia.com/companies-listing/corporate-filings-actions",
     "SERIES:EQ |PURPOSE:INTERIM DIVIDEND - RS 5 PER SHARE |FACE VALUE:10 |RECORD DATE:24-Dec-2026 |BOOK CLOSURE START DATE:- |BOOK CLOSURE END DATE:-", "22-Dec-2026 06:12:14"),
    ("Wipro Limited - Ex-Date: 24-Dec-2026 \n", "https://www.nseindia.com/x", "SERIES:EQ |PURPOSE:BONUS 2:1 |FACE VALUE:2 |RECORD DATE:24-Dec-2026", "22-Dec-2026 06:12:14"),
]  # fmt: skip


def rss(rows) -> bytes:
    from xml.sax.saxutils import escape

    items = "".join(
        f"<item><title>{escape(t)}</title><link>{link}</link><description>{escape(d)}</description><pubDate>{at}</pubDate></item>"
        for t, link, d, at in rows
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>NSE</title>{items}</channel></rss>'.encode()


def test_board_meetings_become_dates():
    found = parse_dates(rss(MEETINGS), NOW)
    assert [(e.symbol, e.kind, e.day, e.title) for e in found] == [
        ("DRREDDY", "meeting", date(2027, 1, 21), "Board meeting"),
        ("DRREDDY", "results", date(2027, 1, 21), "Results"),
        ("M&M", "results", date(2027, 2, 2), "Results"),
        ("GRASIM", "meeting", date(2026, 12, 25), "Board meets on raising funds"),
    ]
    assert found[0].url is None and found[1].url.endswith(".pdf")  # people cannot read the other one
    assert [e.kind for e in tidy(found) if e.symbol == "DRREDDY"] == ["results"]


def test_dividends_splits_and_bonuses_come_with_the_exchanges_own_words():
    found = parse_dates(rss(ACTIONS), NOW)
    assert [(e.symbol, e.kind, e.day, e.title) for e in found] == [
        (
            "TITAN",
            "split",
            date(2026, 12, 23),
            "Face value split (sub-division), from Rs 10 per share to Rs 2 per share",
        ),
        ("COALINDIA", "dividend", date(2026, 12, 24), "Interim dividend, Rs 5 per share"),
        ("WIPRO", "bonus", date(2026, 12, 24), "Bonus 2:1"),
    ]


def filing(title, at=NOW, url=f"{FILES}/a.pdf"):
    return make_news("f", kind="filing", title=title, published_at=at, url=url, symbols=("TCS",))


@pytest.mark.parametrize(
    ("title", "kind", "day"),
    [
        ("TCS: Board Meeting Intimation. Board Meeting to be held on 16-Jan-2027 to inter-alia consider and approve the Unaudited "
         "Financial results of the Company for the Quarterly ended December 2026", "results", date(2027, 1, 16)),
        ("TCS: Record Date. Record date for the purpose of Dividend is 29-Dec-2026", "dividend", date(2026, 12, 29)),
        ("TCS: Record Date. Record date for the purpose of Bonus is 04th January 2027", "bonus", date(2027, 1, 4)),
        ("TCS: Shareholders meeting. Annual General Meeting to be held on June 18, 2027", "agm", date(2027, 6, 18)),
    ],
)  # fmt: skip
def test_dates_in_the_text_of_an_announcement(title, kind, day):
    (event,) = from_filing(filing(title))
    assert (event.symbol, event.kind, event.day, event.url) == ("TCS", kind, day, f"{FILES}/a.pdf")


@pytest.mark.parametrize(
    "title",
    [
        "TCS: Outcome of Board Meeting held on December 22, 2026",
        "TCS: Board Meeting Intimation. Financial results for the quarter ended 31-Dec-2026",  # a period, not the day
        "TCS: Record Date Updates",
        "TCS: Board Meeting to be held on 16-Jan-2019",
        "TCS: Trading window closure until 48 hours after the board meeting",
        "TCS: Board Meeting to be held on 45-Jan-2027",
    ],
)
def test_no_date_is_ever_guessed(title):
    assert from_filing(filing(title)) == []


def event(symbol="TCS", kind="results", day=16, **kw) -> Event:
    base = dict(symbol=symbol, kind=kind, day=date(2027, 1, day), title="Results", url=None, filed_at=NOW)
    return Event(**(base | kw))


async def test_a_moved_meeting_replaces_the_old_date_and_links_are_kept(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        store = EventStore(system.storage)
        before = NOW - timedelta(days=3)
        await store.save([event(day=16, url="https://example.com/a.pdf", filed_at=before), event("INFY", day=14)])
        await store.save([event(day=16, filed_at=before)])
        assert (await store.between(date(2027, 1, 1), date(2027, 2, 1), "TCS"))[0].url == "https://example.com/a.pdf"
        text = "Financial Results. The Board meeting to be held on 16-Jan-2027 has been re-scheduled |Meeting Date: 19-Jan-2027"
        row = ("Tata Consultancy Services Limited", f"{FILES}/b.pdf", text, "22-Dec-2026 18:00:00")
        await store.save(parse_dates(rss([row]), NOW))
        days = [(e.symbol, e.day.day) for e in await store.between(date(2027, 1, 1), date(2027, 2, 1))]
        assert days == [("INFY", 14), ("TCS", 19)]


async def test_everyone_who_signed_in_sees_the_calendar(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana, visitor(system) as ben:
        system.now = NOW
        await ana.post("/api/auth/sign-up", json=ANA)
        assert (await ben.get("/api/calendar")).status_code == 401
        await join(system, ben, BEN)
        store = EventStore(system.storage)
        old = event(day=1, kind="dividend", title="Dividend", filed_at=NOW)
        await store.save([event(), event(kind="meeting", title="Board meeting"), event("INFY", day=14),
                          old.model_copy(update={"day": NOW.date() - timedelta(days=60)})])  # fmt: skip
        found = (await ben.get("/api/calendar")).json()
        assert [(e["symbol"], e["kind"], e["day"]) for e in found] == [
            ("INFY", "results", "2027-01-14"),
            ("TCS", "results", "2027-01-16"),
        ]
        assert len((await ben.get("/api/calendar?symbol=INFY")).json()) == 1


async def test_the_news_service_fills_the_calendar(database_url, redis_url):
    import asyncio

    from news2alert.config import Settings
    from news2alert.news.store import NewsStore
    from news2alert.news.worker import run_news

    now = datetime.now(IST)
    day = (now + timedelta(days=20)).date()
    row = (
        "Infosys Limited",
        f"{FILES}/i.pdf",
        f"Financial Results |Meeting Date: {day:%d-%b-%Y}",
        f"{now:%d-%b-%Y %H:%M:%S}",
    )
    site = Site()
    site.body = rss([row])
    async with running(database_url, redis_url) as system:
        told = f"TCS: Board Meeting Intimation. Board Meeting to be held on {day:%d-%b-%Y} to consider the financial results"
        await NewsStore(system.storage).save(
            [filing(told, at=now - timedelta(days=12))]
        )  # stored before there was a calendar
        settings = Settings(
            _env_file=None, database_url=database_url, redis_url=redis_url, download_models=False, bluesky=False
        )
        feeds = [DATE_FEEDS[0]._replace(url=site.url, every=1)]
        job = asyncio.create_task(run_news(settings, feeds=feeds, status_every=0.1))
        store = EventStore(system.storage)
        for _ in range(100):
            if len(found := await store.between(now.date(), day)) == 2:
                break
            await asyncio.sleep(0.05)
        assert {(e.symbol, e.kind, e.day) for e in found} == {("INFY", "results", day), ("TCS", "results", day)}
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        site.close()
