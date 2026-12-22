from datetime import timedelta

from conftest import OPEN_AT, make_news, make_quote
from test_api import receive, running

from news2alert.models import Quality, Update
from news2alert.news.store import NewsStore
from news2alert.radar.models import ActivityItem, RadarStatus, Shock, ShockMessage
from news2alert.radar.store import RadarStore


def shock(id="TCS:1", symbol="TCS", minutes=5, **kw) -> Shock:
    at = OPEN_AT + timedelta(minutes=minutes)
    base = dict(id=id, symbol=symbol, severity="HIGH", direction=-1, score=66, move=-6.1, started_at=at, peak_at=at,
                reasons=("Down 6.1% today.",))  # fmt: skip
    return Shock(**(base | kw))


async def test_recent_shocks_newest_first(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        await RadarStore(system.storage).save([
            shock(), shock("INFY:1", "INFY", 9), shock("SBIN:1", "SBIN", -60 * 24 * 12),
        ])  # fmt: skip
        found = (await system.http.get("/api/shocks")).json()
        assert [s["symbol"] for s in found] == ["INFY", "TCS"]  # a week at most
        assert found[1]["reasons"] == ["Down 6.1% today."]
        assert [s["symbol"] for s in (await system.http.get("/api/shocks?symbol=TCS")).json()] == ["TCS"]
        assert (await system.http.get("/api/shocks?symbol=NOPE")).status_code == 404


async def test_a_new_shock_rings_on_open_pages(database_url, redis_url):
    async with running(database_url, redis_url) as system, system.socket() as ws:
        await receive(ws, "snapshot")
        await system.bus.publish_shocks(ShockMessage(items=[shock()], alert=True))
        message = await receive(ws, "shocks")
        assert (message["alert"], message["items"][0]["symbol"]) == (True, "TCS")
        await system.bus.publish_shocks(ShockMessage(items=[shock(score=70)], alert=False))
        assert (await receive(ws, "shocks"))["alert"] is False


async def test_status_and_stock_page_carry_the_watch(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        assert (await system.http.get("/api/status")).json()["radar"] is None
        assert (await system.http.get("/api/stocks/TCS")).json()["activity"] is None
        seen = ActivityItem(symbol="TCS", score=40, reasons=("5 accounts posted nearly the same text.",), posts=9)
        await system.bus.set_radar_status(RadarStatus(followed=51, learned=51, activity=[seen]), 60)
        assert (await system.http.get("/api/status")).json()["radar"]["learned"] == 51
        assert (await system.http.get("/api/stocks/TCS")).json()["activity"]["score"] == 40


async def test_demo_pages_use_the_clock_of_the_replay(database_url, redis_url):
    async with running(database_url, redis_url, data_mode="demo") as system:
        system.now = OPEN_AT + timedelta(days=400)
        await system.bus.publish(Update(quotes=[
            make_quote(quality=Quality.DEMO, minute=30).model_copy(update={"received_time": system.now}),
        ]))  # fmt: skip
        await NewsStore(system.storage).save([make_news(str(i), simulated=True, score=0.5) for i in range(3)])
        await RadarStore(system.storage).save([shock(simulated=True)])
        assert (await system.http.get("/api/stocks/TCS")).json()["news_tone"]["items"] == 3
        assert len((await system.http.get("/api/shocks")).json()) == 1
