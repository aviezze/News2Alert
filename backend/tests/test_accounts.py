import asyncio

import httpx
import pytest
import websockets
from conftest import OPEN_AT, make_quote
from test_api import receive, running
from websockets.asyncio.client import connect

from news2alert import api
from news2alert.desk.accounts import Accounts
from news2alert.desk.models import Note
from news2alert.desk.store import DeskStore
from news2alert.models import Update
from news2alert.radar.models import ShockMessage

HERE = {"Origin": "http://localhost:3000"}
ANA = {"email": " Ana@Example.com ", "password": "correct horse"}
BEN = {"email": "ben@example.com", "password": "battery staple"}


def visitor(system) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=str(system.http.base_url), headers=HERE)


async def join(system, client: httpx.AsyncClient, who: dict, **asked) -> None:
    """Signs in somebody whose address is proven."""
    await Accounts(system.storage).create(who["email"].strip().lower(), who["password"], proven=True)
    assert (await client.post("/api/auth/sign-in", json=who, **asked)).status_code == 200


async def test_sign_in_is_off_unless_asked_for(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        me = (await system.http.get("/api/auth/me")).json()
        assert (me["needed"], me["owner"], me["email"]) == (False, True, None)
        assert (await system.http.post("/api/auth/sign-up", json=ANA, headers=HERE)).status_code == 404


async def test_each_person_has_their_own_desk(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system:
        await DeskStore(system.storage).change(lambda d: d.watchlist.append("SBIN"))  # from before sign-in was on
        async with visitor(system) as ana, visitor(system) as ben:
            for path in ("/api/quotes", "/api/desk", "/api/news"):
                assert (await ana.get(path)).status_code == 401
            made = await ana.post("/api/auth/sign-up", json=ANA)
            assert made.json() == {"email": "ana@example.com"}
            assert (
                "httponly" in made.headers["set-cookie"].lower()
                and "samesite=lax" in made.headers["set-cookie"].lower()
            )
            await join(system, ben, BEN)
            assert (await ana.get("/api/desk")).json()["watchlist"] == ["SBIN"]
            await ben.put("/api/desk/watchlist", json=["TCS"])
            assert (await ana.get("/api/desk")).json()["watchlist"] == ["SBIN"]
            assert (await ben.get("/api/desk")).json()["watchlist"] == ["TCS"]
            assert (await ben.get("/api/auth/me")).json()["first"] is False
            token = ben.cookies["news2alert"]
            await ben.post("/api/auth/sign-out")
            assert (await ben.get("/api/desk")).status_code == 401
            ben.cookies.set("news2alert", token)
            assert (await ben.get("/api/desk")).status_code == 401  # the old session is really gone
        kept = await system.storage.pool.fetchval("SELECT password FROM real.accounts LIMIT 1")
        assert ANA["password"] not in kept


async def test_wrong_passwords_and_other_sites_are_refused(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True, allowed_emails="ana@example.com") as system:
        async with visitor(system) as one:
            assert (await one.post("/api/auth/sign-up", json=BEN)).status_code == 403
            assert (await one.post("/api/auth/sign-up", json=ANA | {"password": "short"})).status_code == 422
            assert (
                await one.post("/api/auth/sign-up", json=ANA, headers={"Origin": "https://x.example"})
            ).status_code == 403
            assert (await one.post("/api/auth/sign-up", json=ANA)).status_code == 200
            assert (await one.post("/api/auth/sign-up", json=ANA)).status_code == 403
        async with visitor(system) as two:
            wrong = ANA | {"password": "wrong password"}
            codes = [(await two.post("/api/auth/sign-in", json=wrong)).status_code for _ in range(11)]
            assert codes == [401] * 10 + [429]
            assert (await two.post("/api/auth/sign-in", json=ANA)).status_code == 429  # even the right one, for a while


async def test_live_feed_needs_sign_in_and_alerts_go_to_their_owner(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system:
        await system.bus.publish(Update(quotes=[make_quote()]))
        url = str(system.http.base_url).replace("http", "ws").rstrip("/") + "/ws"
        with pytest.raises(websockets.exceptions.InvalidStatus):
            async with websockets.connect(url, origin=HERE["Origin"]):
                pass
        async with visitor(system) as ana, visitor(system) as ben:
            await ana.post("/api/auth/sign-up", json=ANA)
            await join(system, ben, BEN)
            cookie = {"Cookie": f"news2alert={ben.cookies['news2alert']}"}
            async with websockets.connect(url, origin=HERE["Origin"], additional_headers=cookie) as ws:
                await receive(ws, "snapshot")
                for owner, text in ((1, "for Ana"), (2, "for Ben")):
                    note = Note(id=text, owner=owner, symbol="TCS", text=text, at=OPEN_AT)
                    await system.bus.publish_shocks(ShockMessage(items=[], alert=False, notes=[note]))
                assert (await receive(ws, "shocks"))["notes"][0]["text"] == "for Ben"


async def test_google_sign_in(database_url, redis_url, monkeypatch):
    async def vouched(code, *_):
        return "ana@example.com" if code == "good" else None

    monkeypatch.setattr(api, "google_email", vouched)
    keys = dict(sign_in=True, google_client_id="id", google_client_secret="secret")
    async with running(database_url, redis_url, **keys) as system, visitor(system) as ana:
        ask = await ana.get("/api/auth/google")
        assert (
            ask.headers["location"].startswith("https://accounts.google.com/")
            and "secret" not in ask.headers["location"]
        )
        state = ana.cookies["news2alert-state"]
        forged = await ana.get("/api/auth/google/back?code=good&state=other")
        assert forged.headers["location"].endswith("sign-in=failed")
        await ana.get(f"/api/auth/google/back?code=good&state={state}")
        assert (await ana.get("/api/auth/me")).json()["email"] == "ana@example.com"


async def test_the_live_feed_closes_when_the_session_ends(database_url, redis_url):
    """A connection open since before sign-out, a password change elsewhere, or account deletion must not go on."""
    async with running(database_url, redis_url, sign_in=True) as system:
        async with visitor(system) as ben:
            await join(system, ben, BEN)
            token = ben.cookies["news2alert"]
        async with connect(
            system.ws_url, origin="http://localhost:3000", additional_headers={"Cookie": f"news2alert={token}"}
        ) as ws:
            await receive(ws, "snapshot")
            await Accounts(system.storage).close_session(token)  # as sign-out / password change / delete all do
            with pytest.raises(websockets.ConnectionClosed):
                async with asyncio.timeout(3):
                    while True:
                        await ws.recv()


async def test_the_live_feed_survives_a_database_that_is_away_for_a_moment(database_url, redis_url, monkeypatch):
    async with running(database_url, redis_url, sign_in=True) as system:
        async with visitor(system) as ben:
            await join(system, ben, BEN)
            token = ben.cookies["news2alert"]
        cookie = {"Cookie": f"news2alert={token}"}
        async with connect(system.ws_url, origin="http://localhost:3000", additional_headers=cookie) as ws:
            await receive(ws, "snapshot")
            tries = []

            async def away(self, token, now):
                tries.append(1)
                raise ConnectionRefusedError

            monkeypatch.setattr(Accounts, "who", away)
            async with asyncio.timeout(5):
                while len(tries) < 2:
                    await ws.recv()
                await ws.recv()
