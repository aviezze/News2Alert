import asyncio
import json
from datetime import timedelta

from conftest import OPEN_AT, make_news, make_quote
from test_api import running

from news2alert.models import Quality, Update
from news2alert.news.models import ModelStatus, NewsStatus, SourceStatus
from news2alert.news.store import NewsStore

LATER = OPEN_AT + timedelta(minutes=9)


async def test_news_for_a_company_and_for_everything(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        await NewsStore(system.storage).save([
            make_news("a", published_at=OPEN_AT, title="<b>TCS</b>"), make_news("m", symbols=("M&M",), kind="social"),
        ])  # fmt: skip
        assert [n["id"] for n in (await system.http.get("/api/news", params={"symbol": "M&M"})).json()] == ["m"]
        assert len((await system.http.get("/api/news")).json()) == 2
        assert [n["id"] for n in (await system.http.get("/api/news?kind=news")).json()] == ["a"]
        assert (await system.http.get("/api/news?symbol=NOPE")).status_code == 404
        assert (await system.http.get("/api/news?limit=100000")).status_code == 422
        assert (await system.http.get("/api/news?kind=gossip")).status_code == 422


async def test_stock_page_data(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        await system.bus.publish(Update(quotes=[make_quote("TCS", minute=9)]))
        await NewsStore(system.storage).save([
            *[make_news(f"n{i}", published_at=LATER, score=0.5, tone="BULLISH") for i in range(3)],
            make_news("p", kind="social", published_at=LATER),
        ])  # fmt: skip
        page = (await system.http.get("/api/stocks/TCS")).json()
        assert (page["symbol"], page["name"], page["sector"]) == (
            "TCS",
            "Tata Consultancy Services",
            "Information Technology",
        )
        assert page["news_tone"]["score"] == 0.5
        assert page["news_tone"]["bullish"] == 3
        assert page["social_tone"]["score"] is None
        assert page["social_tone"]["items"] == 1
        assert (await system.http.get("/api/stocks/NOPE")).status_code == 404
        assert (await system.http.get("/api/stocks/M%26M")).json()["symbol"] == "M&M"
        assert (await system.http.get("/api/stocks/NIFTY%2050")).json()["kind"] == "index"


async def test_fresh_news_is_pushed_to_open_pages(database_url, redis_url):
    async with running(database_url, redis_url) as system, system.socket() as ws:
        assert json.loads(await ws.recv())["type"] == "snapshot"
        await asyncio.sleep(0.1)
        await system.bus.publish_news([make_news("a"), make_news("b")])
        await system.bus.publish_news([make_news("a", tone="BULLISH")])
        found = {}
        async with asyncio.timeout(3):
            while found.get("a", {}).get("tone") != "BULLISH":
                message = json.loads(await ws.recv())
                if message["type"] == "news":
                    found |= {n["id"]: n for n in message["items"]}
        assert set(found) == {"a", "b"}


async def test_status_carries_news_sources_and_models(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        assert (await system.http.get("/api/status")).json()["news"] is None
        await system.bus.set_news_status(
            NewsStatus(
                sources=[SourceStatus(name="rbi", label="RBI", state="up", every=300)],
                models=[ModelStatus(name="finbert", label="FinBERT", state="downloading", progress=0.4)],
            ),
            30,
        )
        news = (await system.http.get("/api/status")).json()["news"]
        assert news["sources"][0]["label"] == "RBI"
        assert news["models"][0]["progress"] == 0.4


async def test_demo_and_real_news_stay_apart(database_url, redis_url):
    async with running(database_url, redis_url, data_mode="demo") as demo:
        await NewsStore(demo.storage).save([make_news("d", simulated=True)])
        await demo.bus.publish(Update(quotes=[make_quote(quality=Quality.DEMO)]))
        assert [n["id"] for n in (await demo.http.get("/api/news")).json()] == ["d"]
    async with running(database_url, redis_url) as real:
        assert (await real.http.get("/api/news")).json() == []
