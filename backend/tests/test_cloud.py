"""The small copy for a free host. It has no prices and no owner, and keeps its news in memory too."""

import asyncio
import json
import socket
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import redis.asyncio as redis
from conftest import OPEN_AT, make_bar, make_news
from test_accounts import ANA, BEN, join, visitor
from test_api import running
from test_radar_worker import Past, radar, until

from news2alert import storage as store_module
from news2alert.bus import Bus
from news2alert.cloud import run, usable
from news2alert.config import Settings
from news2alert.models import Bar, Update
from news2alert.news import worker as news_worker
from news2alert.news.memory import news_store
from news2alert.news.store import NewsStore
from news2alert.radar.stories import StoryStore
from news2alert.small_bars import SmallBars
from news2alert.storage import Storage


async def test_the_small_copy_has_no_owner(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True, behind_proxy=True, prices=False, hosted=True) as system:
        door = {"X-Door": "web", "X-Visitor": "9.9.9.9"}
        async with visitor(system) as ana, visitor(system) as ben:
            assert (await ana.get("/api/auth/me", headers=door)).json()["ready"] is True
            for who, new in ((ana, ANA), (ben, BEN)):
                await join(system, who, new, headers=door)
                me = (await who.get("/api/auth/me", headers=door)).json()
                assert me["owner"] is False and me["first"] is False
                assert (await who.get("/api/quotes", headers=door)).status_code == 403
                assert (await who.get("/api/desk", headers=door)).status_code == 200


async def test_news_in_memory_answers_like_the_database(database_url, monkeypatch):
    now = datetime.now(UTC)

    def item(n, **new):
        return make_news().model_copy(
            update={"id": f"i{n}", "published_at": now - timedelta(hours=n), "seen_at": now} | new
        )

    items = [
        item(1, symbols=("TCS",), kind="news"), item(2, symbols=("INFY", "TCS"), kind="social", title="a post"),
        item(3, symbols=(), market=True, kind="official"), item(30, symbols=("INFY",), kind="filing"),
        item(24 * 20, symbols=("TCS",)),
    ]  # fmt: skip
    async with Storage.open(database_url, "real") as storage:
        await NewsStore(storage).save(items[-2:])  # there before the start
        monkeypatch.setattr(store_module, "SMALL", True)
        small, plain = news_store(storage), NewsStore(storage)
        await small.save(items[:3])
        await small.erase_posts(now - timedelta(minutes=90))
        assert (await small.add_source("i1", "Other paper", OPEN_AT)).also == ("Other paper",)
        day = now - timedelta(hours=26)
        for question in (
            {}, {"symbol": "TCS"}, {"market": True}, {"kind": "news"}, {"since": day}, {"since": day, "limit": 1},
            {"before": now - timedelta(hours=2)}, {"before": now - timedelta(days=15)},
        ):  # fmt: skip
            assert await small.find(**question) == await plain.find(**question), question
        for since in (day, now - timedelta(days=60)):  # Lag Lab looks further back than the memory
            assert await small.by_symbol(["TCS", "INFY"], since) == await plain.by_symbol(["TCS", "INFY"], since)
        assert await small.counts(day) == await plain.counts(day)
        assert news_store(storage).changes == small.changes > 0
        json.dumps(small.changes)


def test_the_wrong_database_address_is_explained():
    good = "postgresql://postgres.abc:pw@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    assert usable(good) == usable(good.replace("5432", "6543") + " ") == good
    for bad, reason in (
        ("", "empty"), (good.replace("pw", "[YOUR-DATABASE-PASSWORD]"), "brackets"),
        ("postgresql://postgres:pw@db.abc.supabase.co:5432/postgres", "Session pooler"),
    ):  # fmt: skip
        with pytest.raises(SystemExit, match=reason):
            usable(bad)


async def test_all_parts_run_in_one_process_without_prices(database_url, redis_url, monkeypatch):
    monkeypatch.setattr(store_module, "SMALL", False)  # put back afterwards
    monkeypatch.setattr(news_worker, "SOURCES", ())
    settings = Settings(
        _env_file=None, database_url=database_url, redis_url=redis_url, prices=False, hosted=True, sign_in=True, bluesky=False,
        download_models=False, behind_proxy=True,
    )  # fmt: skip
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    running_copy = asyncio.create_task(run(settings, port))
    try:
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", headers={"X-Door": "web"}) as page:
            for _ in range(100):
                try:
                    me = (await page.get("/api/auth/me")).json()
                    break
                except httpx.HTTPError:
                    await asyncio.sleep(0.05)
            assert me["ready"] is True and me["owner"] is False
        async with Storage.open(database_url, "real") as storage, Bus.open(redis_url, "real") as bus:
            now = datetime.now(UTC)
            item = make_news(id="new", title="TCS CEO resigns with immediate effect", published_at=now, seen_at=now)
            await news_store(storage).save([item])
            for _ in range(150):
                if found := await StoryStore(storage).recent(now - timedelta(hours=1)):
                    break
                await asyncio.sleep(0.1)
            assert [s.symbol for s in found] == ["TCS"]
            assert await bus.latest() == []
        assert not running_copy.done()
    finally:
        running_copy.cancel()
        await asyncio.gather(running_copy, return_exceptions=True)


async def test_the_account_of_the_owners_email_gets_the_full_site(database_url, redis_url):
    hosted = dict(sign_in=True, behind_proxy=True, hosted=True)
    door = {"X-Door": "web", "X-Visitor": "9.9.9.9"}
    async with running(database_url, redis_url, **hosted) as system, visitor(system) as ben, visitor(system) as ana:
        for who, new in ((ben, BEN), (ana, ANA)):
            await join(system, who, new, headers=door)
        assert (await ana.put("/api/desk/watchlist", json=["TCS"], headers=door)).status_code == 200
        assert (await ana.get("/api/quotes", headers=door)).status_code == 403
        cookies = dict(ana.cookies), dict(ben.cookies)
    for _ in range(2):  # a second start changes nothing
        async with running(database_url, redis_url, owner_email=f" {ANA['email'].upper()} ", **hosted) as system:
            async with visitor(system) as ana, visitor(system) as ben, visitor(system) as new:
                ana.cookies.update(cookies[0])
                ben.cookies.update(cookies[1])
                me = (await ana.get("/api/auth/me", headers=door)).json()
                assert me["owner"] is True and me["email"] == ANA["email"].strip().lower()  # still signed in
                assert (await ana.get("/api/desk", headers=door)).json()["watchlist"] == ["TCS"]
                assert (await ana.get("/api/quotes", headers=door)).status_code == 200
                assert (await ben.get("/api/auth/me", headers=door)).json()["owner"] is False
                assert (await ben.get("/api/quotes", headers=door)).status_code == 403
                assert (await new.post("/api/auth/sign-in", json=ANA, headers=door)).status_code == 200


async def test_an_owners_email_without_an_account_makes_nobody_the_owner(database_url, redis_url):
    door = {"X-Door": "web", "X-Visitor": "9.9.9.9"}
    async with (
        running(
            database_url, redis_url, sign_in=True, behind_proxy=True, hosted=True, owner_email="late@example.com"
        ) as system,
        visitor(system) as ben,
    ):
        await join(system, ben, BEN, headers=door)
        assert (await ben.get("/api/auth/me", headers=door)).json()["owner"] is False


async def test_prices_in_the_small_file_answer_like_the_database(database_url, monkeypatch):
    start = datetime(2026, 12, 21, 3, 45, tzinfo=UTC)
    base = make_bar(close=100.0).model_dump() | {"high": 300.0, "low": 1.0, "volume": 5}
    minutes = [Bar(**(base | {"ts": start + timedelta(minutes=n), "close": 100.0 + n})) for n in range(5)]
    days = [Bar(**(base | {"ts": start - timedelta(days=n), "interval": "1d"})) for n in range(3)]
    async with Storage.open(database_url, "real") as plain:
        monkeypatch.setattr(store_module, "SMALL", True)
        monkeypatch.setattr(SmallBars, "_shared", {})
        async with Storage.open(database_url, "real") as small:
            for one in (plain, small):
                await one.write(Update(bars=minutes + days))
                await one.write(Update(bars=[minutes[0].model_copy(update={"close": 200.0})]))
            until = start + timedelta(minutes=4)
            assert await small.day_bars(["TCS", "INFY"], "1m", start, until) == await plain.day_bars(
                ["TCS", "INFY"], "1m", start, until
            )
            assert await small.bar_rows("TCS", "1m", start, until) == await plain.bar_rows("TCS", "1m", start, until)
            assert await small.daily("TCS") == await plain.daily("TCS")
            assert await plain.count("bars") == 8  # nothing of the small one reached the database


async def test_past_prices_are_asked_for_once_per_trading_day_even_after_restarts(database_url, redis_url, monkeypatch):
    monkeypatch.setattr(store_module, "SMALL", True)
    kept = []
    saturday, tuesday = OPEN_AT - timedelta(days=2), OPEN_AT + timedelta(days=1)
    for start, asked in ((saturday, 6), (saturday, 0), (OPEN_AT, 0), (tuesday, 6)):
        monkeypatch.setattr(SmallBars, "_shared", {})  # a restart takes the file with it
        async with redis.from_url(redis_url) as client:
            await client.flushdb()
        past = Past()
        async with radar(database_url, redis_url, start, past, hosted=True) as (storage, bus, *_):

            async def learned(bus=bus):
                status = await bus.radar_status()
                return status and status.learned == 3 and not status.learning and status.past_alerts_per_day is not None

            await until(learned)
            days = OPEN_AT - timedelta(days=120), OPEN_AT
            kept.append([await storage.bar_rows("TCS", interval, *days) for interval in ("1d", "15m")])
        assert len(past.asked) == asked
    first, _, second, _ = kept
    assert len(first[0]) > 60 and len(first[1]) > 900
    for rows, again in zip(first, second, strict=True):
        assert [r[0] for r in again] == [r[0] for r in rows]
        assert [r[1:] for r in again] == [pytest.approx(r[1:], abs=1e-4) for r in rows]


def test_the_live_connection_caps_incoming_frames_so_a_visitor_cannot_fill_memory():
    """A page only ever sends a tiny "still here". Without a cap, 16 MB frames pile up on the free host."""
    from news2alert.api import WS_MAX_SIZE
    from news2alert.cloud import build_server

    assert WS_MAX_SIZE <= 65536
    server = build_server(Settings(_env_file=None))
    assert server.config.ws_max_size == WS_MAX_SIZE
