import asyncio
from datetime import timedelta

import pytest
from conftest import OPEN_AT, make_news, make_quote
from test_api import receive, running
from test_radar_api import shock

from news2alert.config import Settings
from news2alert.desk import lab
from news2alert.desk.models import Desk, PhoneAlerts, Rule
from news2alert.desk.rules import fires, goes_to_phone, in_words
from news2alert.models import Update
from news2alert.radar.worker import run_radar

HERE = {"Origin": "http://localhost:3000"}


def rule(kind="price_above", value=100.0, **kw) -> Rule:
    return Rule(id="r1", symbol="TCS", kind=kind, value=value, created_at=OPEN_AT, **kw)


def test_a_price_alert_uses_only_later_prices_and_rings_once():
    assert fires(rule(), "TCS", make_quote(price=99.9), None, None, False) is None
    assert fires(rule(value=1234567), "TCS", make_quote(price=1234567.5), None, None, False) == (
        "TCS is at ₹12,34,567.50, above your ₹12,34,567.00."
    )
    assert "below your ₹100.00" in fires(rule("price_below"), "TCS", make_quote(price=99), None, None, False)
    assert fires(rule(), "TCS", make_quote(price=101, minute=-5), None, None, False) is None
    assert fires(rule(fired_at=OPEN_AT), "TCS", make_quote(price=101), None, None, False) is None


def test_news_and_unusual_activity_alerts():
    assert "reads badly" in fires(rule("news_bad", None), "TCS", None, -0.3, None, False)
    assert fires(rule("news_bad", None), "TCS", None, 0.3, None, False) is None
    assert fires(rule("news_good", None), "TCS", None, None, None, False) is None
    assert "40 out of 100" in fires(rule("unusual", 40), "TCS", None, None, 40, False)
    assert fires(rule("unusual", 40), "TCS", None, None, 39, False) is None


def test_which_sudden_moves_reach_the_phone():
    assert goes_to_phone(shock(severity="MEDIUM"), Desk()) and not goes_to_phone(shock(severity="LOW"), Desk())
    mine = Desk(watchlist=["INFY"], phone=PhoneAlerts(only_watchlist=True))
    assert not goes_to_phone(shock(), mine) and goes_to_phone(shock(symbol="INFY"), mine)
    assert not goes_to_phone(shock(severity="CRITICAL"), Desk(phone=PhoneAlerts(shocks_from="OFF")))
    assert in_words(shock(), "TCS").startswith("TCS fell 6.1% (high)\n")


async def test_the_page_can_set_everything_up_and_other_sites_cannot(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        new = {"symbol": "TCS", "kind": "price_above", "value": 90}
        for headers in ({}, {"Origin": "https://evil.example"}):
            assert (await system.http.post("/api/desk/rules", json=new, headers=headers)).status_code == 403
        for wrong in (new | {"value": None}, new | {"value": -1}, new | {"kind": "unusual", "value": 101}):
            assert (await system.http.post("/api/desk/rules", json=wrong, headers=HERE)).status_code == 422
        assert (await system.http.put("/api/desk/watchlist", json=["NOPE"], headers=HERE)).status_code == 404
        await system.http.put("/api/desk/watchlist", json=["TCS", "INFY", "TCS"], headers=HERE)
        await system.http.put("/api/desk/phone", json={"shocks_from": "HIGH", "only_watchlist": True}, headers=HERE)
        await system.http.post("/api/desk/rules", json=new, headers=HERE)
        desk = (await system.http.get("/api/desk")).json()
        assert desk["watchlist"] == ["TCS", "INFY"] and desk["phone"]["shocks_from"] == "HIGH"
        assert desk["chat"] is None and desk["rules"][0]["value"] == 90
        gone = await system.http.delete(f"/api/desk/rules/{desk['rules'][0]['id']}", headers=HERE)
        assert gone.json()["rules"] == [] and gone.json()["watchlist"] == ["TCS", "INFY"]


async def test_an_alert_reaches_the_open_page_once(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        await system.http.post(
            "/api/desk/rules", json={"symbol": "TCS", "kind": "price_above", "value": 90}, headers=HERE
        )
        await system.bus.publish(Update(quotes=[make_quote(price=95, minute=60 * 24)]))
        settings = Settings(_env_file=None, database_url=database_url, redis_url=redis_url)
        async with system.socket() as ws:
            await receive(ws, "snapshot")
            job = asyncio.create_task(run_radar(settings, None, now=lambda: OPEN_AT, every=0.05, symbols=["TCS"]))
            message = await receive(ws, "shocks", lambda m: m["notes"])
            await asyncio.sleep(0.2)
            assert not job.done()
            job.cancel()
            await asyncio.gather(job, return_exceptions=True)
        assert message["notes"][0]["text"] == "Tata Consultancy Services is at ₹95.00, above your ₹90.00."
        (done,) = (await system.http.get("/api/desk")).json()["rules"]
        assert done["fired_at"] and done["said"].startswith("Tata")


def test_lab_measures_from_the_first_price_after_the_story():
    bars = [(OPEN_AT + timedelta(minutes=15 * i), 100.0 + i, 101.0 + i, 5) for i in range(30)]
    items = [make_news("a", published_at=OPEN_AT + timedelta(minutes=10), score=0.5),
             make_news("b", published_at=OPEN_AT + timedelta(minutes=14), score=-0.1),
             make_news("c", published_at=OPEN_AT, promo=("sure profit",))]  # fmt: skip
    found = lab.cases(items, bars)
    assert found["15 minutes"] == [(pytest.approx(0.2), 2, pytest.approx(100 * (102 / 101 - 1)))]
    assert found["1 day"] and not found["3 days"]


def test_lab_waits_for_enough_cases():
    few = {lag: [(0.1 * i, 1, 0.2 * i) for i in range(19)] for lag in lab.LAGS}
    assert lab.table([few])[0].tone is None and lab.table([few])[0].cases == 19
    row = lab.table([few, few])[0]
    assert row.tone == pytest.approx(1) and row.tone_chance < 0.01 and row.count is None
