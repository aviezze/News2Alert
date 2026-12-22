"""Prices and buy or sell signals are for the owner alone. These tests try to get at them as somebody else."""

import asyncio
import json
import re

import pytest
import websockets
from conftest import OPEN_AT, make_bar, make_news, make_quote
from test_accounts import ANA, BEN, HERE, join, visitor
from test_api import receive, running
from test_radar_api import shock

from news2alert.models import Update
from news2alert.news.store import NewsStore
from news2alert.radar.models import ShockMessage, StoryAlert
from news2alert.radar.stories import StoryStore

VISITORS_MAY = {"/api/rumours", "/api/calendar", "/api/briefs", 
    "/api/auth/me", "/api/auth/google", "/api/auth/google/back", "/api/front", "/api/status", "/api/stocks/{symbol}",
    "/api/news", "/api/instruments", "/api/desk", "/api/stories", "/api/tones",
}  # fmt: skip
PRICE = "4321.98"


def story(id="TCS:n1", symbol="TCS", **kw) -> StoryAlert:
    base = dict(
        id=id, symbol=symbol, severity="HIGH", direction=-1, title="TCS profit misses estimates",
        url="https://example.com/a", label="Business Standard", published_at=OPEN_AT, at=OPEN_AT,
        reasons=("Results below what was expected.",),
    )  # fmt: skip
    return StoryAlert(**(base | kw))


async def people(system):
    """The owner is whoever made the first account."""
    ana, ben = visitor(system), visitor(system)
    await ana.post("/api/auth/sign-up", json=ANA)
    await join(system, ben, BEN)
    return ana, ben


async def test_a_visitor_cannot_read_a_price_anywhere(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system:
        await system.bus.publish(Update(quotes=[make_quote(price=float(PRICE))], bars=[make_bar(close=float(PRICE))]))
        await system.storage.write(Update(bars=[make_bar(close=float(PRICE))]))
        ana, ben = await people(system)
        routes = {r.path for r in system.app.routes if getattr(r, "methods", None) and "GET" in r.methods}
        routes = {r for r in routes if r.startswith("/api/")}
        assert VISITORS_MAY < routes
        for route in sorted(routes - {"/api/auth/google", "/api/auth/google/back"}):
            path = re.sub(r"\{symbol\}", "TCS", route) + (
                "?symbol=TCS" if route in ("/api/candles", "/api/backtest") else ""
            )
            answer = await ben.get(path)
            assert PRICE not in answer.text, path
            assert answer.status_code == (200 if route in VISITORS_MAY else 403), path
        assert PRICE in (await ana.get("/api/quotes")).text  # the owner still sees it


async def test_the_owner_can_see_the_site_exactly_as_others_do(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True, visitors_hide="Business Standard") as system:
        await system.bus.publish(Update(quotes=[make_quote(price=float(PRICE))], bars=[make_bar(close=float(PRICE))]))
        await NewsStore(system.storage).save([make_news("a", symbols=("TCS",))])
        await StoryStore(system.storage).save([story()])
        ana, ben = await people(system)
        for who in (ana, ben):
            who.cookies.set("news2alert-as-others", "1")
        for route in sorted({r.path for r in system.app.routes if "GET" in (getattr(r, "methods", None) or ())}):
            if not route.startswith("/api/") or "google" in route:
                continue
            path = route.replace("{symbol}", "TCS") + (
                "?symbol=TCS" if route in ("/api/candles", "/api/backtest") else ""
            )
            answers = await ana.get(path), await ben.get(path)
            assert answers[0].status_code == answers[1].status_code, path
            assert PRICE not in answers[0].text, path
            if route in ("/api/news", "/api/stories", "/api/tones", "/api/stocks/{symbol}", "/api/instruments"):
                assert answers[0].json() == answers[1].json(), path
        price = {"symbol": "TCS", "kind": "price_above", "value": 1}
        assert (await ana.post("/api/desk/rules", json=price)).status_code == 403
        me = (await ana.get("/api/auth/me")).json()
        assert (me["owner"], me["as_others"]) == (False, True)
        url = str(system.http.base_url).replace("http", "ws").rstrip("/") + "/ws"
        cookie = {"Cookie": f"news2alert={ana.cookies['news2alert']}; news2alert-as-others=1"}
        async with websockets.connect(url, origin=HERE["Origin"], additional_headers=cookie) as ws:
            first = json.loads(await ws.recv())
            assert first["quotes"] == [] and first["status"]["radar"] is None

        me = (await ben.get("/api/auth/me")).json()  # it gives nobody anything
        assert (me["owner"], me["as_others"]) == (False, False)
        ana.cookies.delete("news2alert-as-others")
        me = (await ana.get("/api/auth/me")).json()
        assert (me["owner"], me["as_others"]) == (True, False)
        assert PRICE in (await ana.get("/api/quotes")).text


async def test_new_pages_are_closed_to_visitors_until_opened(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system:
        _, ben = await people(system)
        for path in (
            "/api/anything-new",
            "/api/quotes/",
            "//api/quotes",
            "/api/stocks/../quotes",
            "/api/stocks%2F..%2Fquotes",
        ):
            assert (await ben.get(path)).status_code in (307, 403, 404), path
            assert PRICE not in (await ben.get(path, follow_redirects=True)).text


async def test_a_visitors_live_feed_has_news_but_no_prices_or_moves(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system:
        await system.bus.publish(Update(quotes=[make_quote(price=float(PRICE))]))
        _, ben = await people(system)
        url = str(system.http.base_url).replace("http", "ws").rstrip("/") + "/ws"
        cookie = {"Cookie": f"news2alert={ben.cookies['news2alert']}"}
        async with websockets.connect(url, origin=HERE["Origin"], additional_headers=cookie) as ws:
            first = json.loads(await ws.recv())
            assert first["quotes"] == [] and first["status"]["unavailable"] == {} and first["status"]["radar"] is None
            await system.bus.publish(Update(quotes=[make_quote(price=float(PRICE), minute=2)]))
            await system.bus.publish_shocks(ShockMessage(items=[shock()], alert=True))
            await system.bus.publish_shocks(ShockMessage(items=[], alert=False, stories=[story()]))
            seen = []
            message = await receive(ws, "shocks", lambda m: seen.append(m) or m["stories"])
            assert message["items"] == [] and message["stories"][0]["title"] == "TCS profit misses estimates"
            assert "6.1" not in json.dumps(seen)
            await system.bus.publish_news([make_news("live")])
            seen_types = {json.loads(await asyncio.wait_for(ws.recv(), 3))["type"] for _ in range(4)}
            assert "quotes" not in seen_types


async def test_visitors_can_set_news_alerts_but_not_price_alerts(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system:
        ana, ben = await people(system)
        price, news = {"symbol": "TCS", "kind": "price_above", "value": 1}, {"symbol": "TCS", "kind": "news_bad"}
        assert (await ben.post("/api/desk/rules", json=price)).status_code == 403
        assert (
            await ben.post("/api/desk/rules", json={"symbol": "TCS", "kind": "unusual", "value": 5})
        ).status_code == 403
        assert (await ben.post("/api/desk/rules", json=news)).status_code == 200
        assert (await ana.post("/api/desk/rules", json=price)).status_code == 200


async def test_visitor_pages_show_news_tone_and_leave_out_hidden_sources(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True, visitors_hide="Business Standard") as system:
        store = NewsStore(system.storage)
        await store.save(
            [make_news("a", symbols=("TCS",)), make_news("b", label="NSE filing", kind="filing", source="nse")]
        )
        await StoryStore(system.storage).save([story(), story("TCS:b", label="NSE filing")])
        ana, ben = await people(system)
        assert {n["id"] for n in (await ana.get("/api/news")).json()} == {"a", "b"}
        assert {n["id"] for n in (await ben.get("/api/news")).json()} == {"b"}
        assert {s["id"] for s in (await ben.get("/api/stories")).json()} == {"TCS:b"}
        tcs = next(t for t in (await ben.get("/api/tones")).json() if t["symbol"] == "TCS")
        assert tcs["news"]["items"] == 1 and tcs["newest"]["label"] == "NSE filing"
        assert (await ben.get("/api/stocks/TCS")).json()["activity"] is None
        front = (await visitor(system).get("/api/front")).json()
        assert [s["id"] for s in front["stories"]] == ["TCS:b"] and "email" not in json.dumps(front)


async def test_nothing_but_the_front_page_is_open_without_signing_in(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system:
        await people(system)
        stranger = visitor(system)
        for route in VISITORS_MAY - {"/api/auth/me", "/api/auth/google", "/api/auth/google/back", "/api/front"}:
            assert (await stranger.get(route.replace("{symbol}", "TCS"))).status_code == 401, route
        with pytest.raises(websockets.exceptions.InvalidStatus):
            async with websockets.connect(str(system.http.base_url).replace("http", "ws").rstrip("/") + "/ws"):
                pass


async def test_a_copy_without_sign_in_never_answers_from_outside(database_url, redis_url):
    """Without sign-in everyone would be the owner."""
    async with running(database_url, redis_url, behind_proxy=True) as system:
        far, near = {"X-Door": "tunnel"}, {"X-Door": "local"}
        assert (await system.http.get("/api/quotes", headers=near)).status_code == 200
        for path in ("/api/quotes", "/api/auth/me", "/api/front"):
            assert (await system.http.get(path, headers=far)).status_code == 403
        with pytest.raises(websockets.exceptions.InvalidStatus):
            async with websockets.connect(system.ws_url, additional_headers=far):
                pass
