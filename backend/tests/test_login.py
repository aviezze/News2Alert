"""Forgotten passwords, confirmed emails, changing and deleting accounts, and attempts to break in."""

import asyncio
import re

import pytest
from test_accounts import ANA, BEN, HERE, join, visitor
from test_api import running

from news2alert.desk import mail
from news2alert.desk.accounts import Accounts, hashed, matches
from news2alert.desk.chats import Chats
from news2alert.desk.models import Desk
from news2alert.desk.store import DeskStore

NEW = "a brand new password"


@pytest.fixture
def letters(monkeypatch):
    sent: list[tuple[str, str]] = []

    async def send(self, text, to=None, subject=None):
        sent.append((to, text))
        return True

    monkeypatch.setattr(mail.Mail, "send", send)
    return sent


def code_in(text: str) -> str:
    return re.search(r"\b\d{8}\b", text)[0]


async def soon(check):
    for _ in range(100):
        if found := check():
            return found
        await asyncio.sleep(0.02)
    raise AssertionError("it did not arrive")


MAIL = dict(sign_in=True, mail_user="site@example.com", mail_password="x")


async def test_with_email_set_up_an_address_must_be_confirmed(database_url, redis_url, letters):
    async with running(database_url, redis_url, **MAIL) as system, visitor(system) as ana, visitor(system) as ben:
        await ana.post("/api/auth/sign-up", json=ANA)  # the owner, on this computer
        assert (await ana.get("/api/auth/me")).json()["confirmed"] is True
        await ben.post("/api/auth/sign-up", json=BEN)
        assert (await ben.get("/api/auth/me")).json()["confirmed"] is False
        assert (await ben.get("/api/news")).status_code == 403
        to, text = await soon(lambda: letters and letters[-1])
        assert to == "ben@example.com"
        assert (await ben.post("/api/auth/confirm", json={"code": "00000000"})).status_code == 400
        assert (await ben.post("/api/auth/confirm", json={"code": code_in(text)})).status_code == 200
        assert (await ben.get("/api/news")).status_code == 200


async def test_a_forgotten_password_is_reset_with_a_code_that_works_once(database_url, redis_url, letters):
    async with running(database_url, redis_url, **MAIL) as system, visitor(system) as ana, visitor(system) as other:
        await ana.post("/api/auth/sign-up", json=ANA)
        known = await other.post("/api/auth/forgot", json={"email": "ana@example.com"})
        unknown = await other.post("/api/auth/forgot", json={"email": "nobody@example.com"})
        assert (
            known.status_code == unknown.status_code == 200 and known.json() == unknown.json()
        )  # tells nobody who is here
        _, text = await soon(lambda: letters and letters[-1])
        assert len(letters) == 1
        reset = {"email": "ana@example.com", "code": code_in(text), "password": NEW}
        assert (await other.post("/api/auth/reset", json=reset)).status_code == 200
        assert (await other.get("/api/auth/me")).json()["email"] == "ana@example.com"
        assert (await ana.get("/api/news")).status_code == 401  # everyone else is signed out
        assert (await other.post("/api/auth/reset", json=reset)).status_code == 400
        assert (await ana.post("/api/auth/sign-in", json=ANA)).status_code == 401
        assert (
            await ana.post("/api/auth/sign-in", json={"email": "ana@example.com", "password": NEW})
        ).status_code == 200


async def test_a_code_cannot_be_guessed(database_url, redis_url, letters):
    async with running(database_url, redis_url, **MAIL) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA)
        await ana.post("/api/auth/forgot", json={"email": "ana@example.com"})
        _, text = await soon(lambda: letters and letters[-1])
        for n in range(5):
            wrong = {"email": "ana@example.com", "code": f"{n:08d}", "password": NEW}
            assert (await ana.post("/api/auth/reset", json=wrong)).status_code == 400
        right = {"email": "ana@example.com", "code": code_in(text), "password": NEW}
        assert (await ana.post("/api/auth/reset", json=right)).status_code == 400  # used up by the wrong tries
        for _ in range(6):
            await ana.post("/api/auth/forgot", json={"email": "ana@example.com"})
        await asyncio.sleep(0.2)
        assert len(letters) == 3  # nobody can flood an inbox


async def test_a_code_can_come_by_telegram_when_there_is_no_email(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA)
        await Chats(system.storage).connect(1, 777, "Ana")
        await ana.post("/api/auth/forgot", json={"email": "ana@example.com"})
        message = None
        for _ in range(100):
            if message := await system.bus.next_message(wait=0.05):
                break
        assert message.account == 1 and message.private
        reset = {"email": "ana@example.com", "code": code_in(message.text), "password": NEW}
        assert (await ana.post("/api/auth/reset", json=reset)).status_code == 200


async def test_changing_the_password_signs_out_everywhere_else(database_url, redis_url):
    async with (
        running(database_url, redis_url, sign_in=True) as system,
        visitor(system) as here,
        visitor(system) as phone,
    ):
        await here.post("/api/auth/sign-up", json=ANA)
        await phone.post("/api/auth/sign-in", json=ANA)
        wrong = {"old": "not my password", "new": NEW}
        assert (await here.post("/api/auth/password", json=wrong)).status_code == 401
        assert (await here.post("/api/auth/password", json={"old": ANA["password"], "new": "short"})).status_code == 422
        assert (await here.post("/api/auth/password", json={"old": ANA["password"], "new": NEW})).status_code == 200
        assert (await here.get("/api/desk")).status_code == 200
        assert (await phone.get("/api/desk")).status_code == 401


async def test_deleting_an_account_removes_everything_about_it(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana, visitor(system) as ben:
        await ana.post("/api/auth/sign-up", json=ANA)
        await join(system, ben, BEN)
        await ben.put("/api/desk/watchlist", json=["TCS"])
        await Chats(system.storage).connect(2, 888, "Ben")
        assert (await ben.post("/api/auth/delete", json={"password": "wrong password"})).status_code == 401
        assert (await ana.post("/api/auth/delete", json={"password": ANA["password"]})).status_code == 409  # the owner
        assert (await ben.post("/api/auth/delete", json={"password": BEN["password"]})).status_code == 200
        assert (await ben.get("/api/desk")).status_code == 401
        assert await DeskStore(system.storage).get(2) == Desk() and await Chats(system.storage).of(2) is None
        await join(system, ben, BEN)
        assert (await ben.get("/api/desk")).json()["watchlist"] == []


async def test_only_this_computer_can_make_the_owner(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True, behind_proxy=True) as system, visitor(system) as thief:
        far = {"X-Door": "tunnel", "X-Visitor": "9.9.9.9"}
        assert (await thief.post("/api/auth/sign-up", json=BEN, headers=far)).status_code == 403
        assert (await thief.get("/api/auth/me", headers=far)).json()["ready"] is False
        near = {"X-Door": "local", "X-Visitor": "127.0.0.1"}
        assert (await thief.post("/api/auth/sign-up", json=ANA, headers=near)).status_code == 200
        assert (await thief.get("/api/auth/me", headers=far)).json()["owner"] is True
        async with visitor(system) as ben:
            await join(system, ben, BEN, headers=far)
            assert (await ben.get("/api/auth/me", headers=far)).json()["owner"] is False


async def test_on_a_server_the_owner_starts_with_the_installers_code(database_url, redis_url):
    async with (
        running(database_url, redis_url, sign_in=True, behind_proxy=True, owner_code="right-code") as system,
        visitor(system) as me,
        visitor(system) as ben,
    ):
        web = {"X-Door": "web", "X-Visitor": "9.9.9.9"}
        for wrong in ({}, {"owner_code": ""}, {"owner_code": "right-cod"}, {"owner_code": "réponse"}):
            assert (await ben.post("/api/auth/sign-up", json=BEN | wrong, headers=web)).status_code == 403, wrong
        assert (
            await me.post("/api/auth/sign-up", json=ANA | {"owner_code": "right-code"}, headers=web)
        ).status_code == 200
        assert (await me.get("/api/auth/me", headers=web)).json()["owner"] is True
        # Used once. Later it is worth nothing.
        assert (
            await ben.post("/api/auth/sign-up", json=BEN | {"owner_code": "right-code"}, headers=web)
        ).status_code == 403
        assert (await ben.get("/api/auth/me", headers=web)).json()["owner"] is False


async def test_two_first_accounts_at_once_make_one_owner(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system:
        accounts = Accounts(system.storage)
        made = await asyncio.gather(*(accounts.create_owner(f"p{n}@example.com", NEW) for n in range(5)))
        assert sorted(m is not None for m in made) == [False] * 4 + [True] and 1 in made
        assert await accounts.create("later@example.com", NEW) > 1


async def test_changes_need_the_sites_own_page(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True, allowed_origins=[]) as system, visitor(system) as ana:
        host = str(system.http.base_url).rstrip("/")
        assert (await ana.post("/api/auth/sign-up", json=ANA, headers={"Origin": host})).status_code == 200
        for origin in ("https://evil.example", "null", host + ".evil.example", "http://localhost:3000"):
            answer = await ana.put("/api/desk/watchlist", json=["TCS"], headers={"Origin": origin})
            assert answer.status_code == 403, origin
        plain = await system.http.put("/api/desk/watchlist", json=["TCS"], cookies=dict(ana.cookies))
        assert plain.status_code == 403  # no origin at all


async def test_the_cookie_is_https_only_when_the_site_is(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True, behind_proxy=True) as system, visitor(system) as ana:
        near = {"X-Door": "local", "X-Forwarded-Proto": "http"}
        made = await ana.post("/api/auth/sign-up", json=ANA, headers=near)
        assert "secure" not in made.headers["set-cookie"].lower()
        safe = await ana.post("/api/auth/sign-in", json=ANA, headers={"X-Door": "web", "X-Forwarded-Proto": "https"})
        assert "secure" in safe.headers["set-cookie"].lower() and "httponly" in safe.headers["set-cookie"].lower()


async def test_one_visitor_cannot_lock_the_owner_out(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True, behind_proxy=True) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA, headers={"X-Door": "local", "X-Visitor": "127.0.0.1"})
        bad = ANA | {"password": "wrong password"}
        far = {"X-Door": "tunnel", "X-Visitor": "9.9.9.9"}
        codes = [(await ana.post("/api/auth/sign-in", json=bad, headers=far)).status_code for _ in range(11)]
        assert codes == [401] * 10 + [429]
        assert (await ana.post("/api/auth/sign-in", json=ANA, headers={"X-Visitor": "8.8.8.8"})).status_code == 200


async def test_owner_pages_keep_working_without_sign_in(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        assert (await system.http.get("/api/quotes")).status_code == 200
        me = (await system.http.get("/api/auth/me")).json()
        assert me["needed"] is False and me["owner"] is True
        assert (await system.http.put("/api/desk/watchlist", json=["TCS"], headers=HERE)).status_code == 200


def test_passwords_are_kept_as_slow_hashes_and_old_ones_still_work():
    kept = hashed("correct horse")
    assert matches("correct horse", kept) and not matches("wrong", kept) and "correct" not in kept
    old = (
        "00000000000000000000000000000000$"
        + __import__("hashlib").scrypt(b"correct horse", salt=bytes(16), n=2**14, r=8, p=1, dklen=32).hex()
    )
    assert matches("correct horse", old) and not matches("wrong", old)


async def test_guesses_sent_all_at_once_are_counted_too(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA)
        guesses = [ana.post("/api/auth/sign-in", json=ANA | {"password": f"wrong guess {n}"}) for n in range(30)]
        codes = [r.status_code for r in await asyncio.gather(*guesses)]
        assert codes.count(401) == 10 and codes.count(429) == 20
        changes = [ana.post("/api/auth/password", json={"old": f"wrong guess {n}", "new": NEW}) for n in range(5)]
        assert {r.status_code for r in await asyncio.gather(*changes)} == {429}


async def test_many_people_behind_one_address_can_sign_in(database_url, redis_url):
    """A hostel or an office shares one internet address."""
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA)
        for _ in range(70):
            assert (await ana.post("/api/auth/sign-in", json=ANA)).status_code == 200
