import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

import httpx
import pytest
import uvicorn
import websockets
from conftest import OPEN_AT, make_bar, make_quote
from websockets.asyncio.client import connect

from news2alert.api import create_app
from news2alert.bus import Bus, Replay, WorkerStatus
from news2alert.config import Settings
from news2alert.market.clock import IST
from news2alert.market.universe import priced
from news2alert.models import ProviderStatus, Quality, Update
from news2alert.storage import Storage

ORIGIN = "http://localhost:3000"
UP = WorkerStatus(providers=[ProviderStatus(name="yfinance", quality=Quality.DELAYED, state="up")])


class System:
    def __init__(self, base, bus, storage, app=None):
        self.app = app
        self.http = httpx.AsyncClient(base_url=base)
        self.ws_url = base.replace("http", "ws") + "/ws"
        self.bus, self.storage = bus, storage
        self.now = OPEN_AT + timedelta(minutes=10)

    def socket(self, origin=ORIGIN):
        return connect(self.ws_url, origin=origin)


@asynccontextmanager
async def running(database_url, redis_url, **settings):
    s = Settings(_env_file=None, database_url=database_url, redis_url=redis_url, **settings)
    async with Bus.open(redis_url, s.namespace) as bus, Storage.open(database_url, s.namespace) as storage:
        holder = {}
        app = create_app(
            s, now=lambda: holder["system"].now, status_every=0.1, flush_every=0.02, auth_recheck_every=0.1
        )
        server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning", lifespan="on"))
        holder["system"] = system = System("http://placeholder", bus, storage)
        task = asyncio.create_task(server.serve())
        while not server.started:
            await asyncio.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        system = System(f"http://127.0.0.1:{port}", bus, storage, app)
        holder["system"] = system
        try:
            yield system
        finally:
            await system.http.aclose()
            server.should_exit = True
            await task


@pytest.fixture
async def system(database_url, redis_url):
    async with running(database_url, redis_url) as s:
        await s.bus.set_worker_status(UP, ttl=60)
        yield s


async def receive(ws, kind, check=lambda m: True):
    async with asyncio.timeout(3):
        while True:
            message = json.loads(await ws.recv())
            if message["type"] == kind and check(message):
                return message


async def test_snapshot_then_live_update(system):
    await system.bus.publish(Update(quotes=[make_quote(price=100, minute=8)]))
    async with system.socket() as ws:
        snapshot = await receive(ws, "snapshot")
        assert [(q["symbol"], q["price"], q["quality"]) for q in snapshot["quotes"]] == [("TCS", 100, "DELAYED")]
        assert snapshot["status"]["market"]["session"] == "OPEN"
        await system.bus.publish(Update(quotes=[make_quote(price=101, minute=9)]))
        update = await receive(ws, "quotes")
        assert update["quotes"][0]["price"] == 101
        assert update["quotes"][0]["change"] == pytest.approx(2)


async def test_old_prices_are_reported_as_unavailable_not_sent(system):
    await system.bus.publish(Update(quotes=[make_quote(price=100, minute=1), make_quote("INFY", 50, minute=55)]))
    system.now = OPEN_AT + timedelta(minutes=60)
    async with system.socket() as ws:
        snapshot = await receive(ws, "snapshot")
    assert [q["symbol"] for q in snapshot["quotes"]] == ["INFY"]
    unavailable = snapshot["status"]["unavailable"]
    assert datetime.fromisoformat(unavailable["TCS"]) == OPEN_AT + timedelta(minutes=1)
    assert unavailable["SBIN"] is None
    assert "INFY" not in unavailable


async def test_a_price_that_goes_stale_is_withdrawn_from_an_open_page(system):
    await system.bus.publish(Update(quotes=[make_quote(price=100, minute=8)]))
    async with system.socket() as ws:
        await receive(ws, "status", lambda m: "TCS" not in m["status"]["unavailable"])
        system.now = OPEN_AT + timedelta(hours=2)
        await receive(ws, "status", lambda m: "TCS" in m["status"]["unavailable"])


async def test_rest_quotes_match_the_socket(system):
    await system.bus.publish(Update(quotes=[make_quote(price=100, minute=8)]))
    body = (await system.http.get("/api/quotes")).json()
    assert [q["symbol"] for q in body["quotes"]] == ["TCS"]
    assert len(body["status"]["unavailable"]) == len(priced()) - 1


async def test_sparkline_stops_at_the_replay_clock(database_url, redis_url):
    async with running(database_url, redis_url, data_mode="demo") as s:
        bars = [make_bar(minute=m, close=100 + m, quality=Quality.DEMO) for m in range(10)]
        await s.storage.write(Update(bars=bars))
        await s.bus.publish(Update(quotes=[make_quote(minute=4, quality=Quality.DEMO)]))
        s.now = OPEN_AT + timedelta(minutes=4)
        lines = (await s.http.get("/api/sparklines")).json()
    assert [point[1] for point in lines["TCS"]] == [100, 101, 102, 103]


async def test_sparkline_shows_only_the_day_of_the_price(system):
    yesterday = make_bar(close=90).model_copy(update={"ts": OPEN_AT - timedelta(days=3)})
    await system.storage.write(Update(bars=[yesterday, make_bar(minute=0, close=100)]))
    await system.bus.publish(Update(quotes=[make_quote(minute=8)]))
    lines = (await system.http.get("/api/sparklines")).json()
    assert [p[1] for p in lines["TCS"]] == [100]


async def test_health_follows_the_worker(system):
    response = await system.http.get("/health")
    assert (response.status_code, response.json()["status"]) == (200, "ok")
    await system.bus.clear()
    response = await system.http.get("/health")
    assert response.status_code == 503
    assert response.json()["worker"] == "down"


async def test_health_is_degraded_when_no_provider_works(system):
    down = WorkerStatus(providers=[ProviderStatus(name="yfinance", quality=Quality.DELAYED, state="down")])
    await system.bus.set_worker_status(down, ttl=60)
    response = await system.http.get("/health")
    assert (response.status_code, response.json()["status"]) == (200, "degraded")


async def test_page_is_told_when_the_worker_stops(system):
    async with system.socket() as ws:
        await receive(ws, "status", lambda m: m["status"]["worker_alive"])
        await system.bus.clear()
        await receive(ws, "status", lambda m: not m["status"]["worker_alive"])


async def test_demo_says_what_is_being_replayed(database_url, redis_url):
    async with running(database_url, redis_url, data_mode="demo") as s:
        replay = Replay(kind="simulated", label="Simulated prices, not real", speed=60, max_silence=10)
        await s.bus.set_worker_status(UP.model_copy(update={"replay": replay}), ttl=60)
        status = (await s.http.get("/api/status")).json()
    assert status["data_mode"] == "demo"
    assert status["replay"]["kind"] == "simulated"


async def test_other_websites_cannot_open_the_socket(system):
    with pytest.raises(websockets.InvalidStatus):
        async with system.socket(origin="https://evil.example"):
            pass


async def test_too_many_requests_are_refused_but_health_is_not(database_url, redis_url):
    async with running(database_url, redis_url, rate_limit_per_minute=3) as s:
        codes = [(await s.http.get("/api/instruments")).status_code for _ in range(5)]
        assert codes == [200, 200, 200, 429, 429]
        assert (await s.http.get("/health")).status_code != 429
        s.now += timedelta(minutes=1)
        assert (await s.http.get("/api/instruments")).status_code == 200


async def test_instruments_have_names_and_sectors(system):
    rows = (await system.http.get("/api/instruments")).json()
    assert len(rows) == 205 and sum(r["priced"] for r in rows) == 55
    assert rows[0] == {
        "symbol": "NIFTY 50",
        "name": "Nifty 50",
        "sector": "Index",
        "kind": "index",
        "groups": [],
        "priced": True,
    }


async def test_market_clock_uses_ist(system):
    system.now = datetime(2026, 12, 25, 11, 0, tzinfo=IST)
    market = (await system.http.get("/api/status")).json()["market"]
    assert market["session"] == "CLOSED"
    assert "Christmas" in market["note"]


async def test_status_describes_the_day_on_screen(system):
    system.now = datetime(2026, 12, 25, 11, 0, tzinfo=IST)  # Christmas, so the screen shows the 24th
    shown = OPEN_AT.replace(day=24, hour=15, minute=30)
    await system.bus.publish(Update(quotes=[make_quote().model_copy(update={"event_time": shown})]))
    day = (await system.http.get("/api/status")).json()["day"]
    assert day["date"] == "2026-12-24"
    assert [p["session"] for p in day["phases"]] == ["PRE_OPEN", "OPEN", "CLOSING_AUCTION", "POST_CLOSE"]
    assert datetime.fromisoformat(day["phases"][1]["start"]) == OPEN_AT.replace(day=24)


async def test_status_uses_today_when_nothing_is_on_screen(system):
    assert (await system.http.get("/api/status")).json()["day"]["date"] == "2026-12-21"
