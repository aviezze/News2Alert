"""Nobody gets in with an email address that they have not shown to be theirs."""

import asyncio
from datetime import UTC, datetime

import httpx
import pytest
from test_accounts import ANA, BEN, join, visitor
from test_api import running
from test_login import MAIL, NEW, code_in, letters, soon  # noqa: F401 - letters is a fixture

from news2alert import api
from news2alert.api import place
from news2alert.desk.accounts import Accounts
from news2alert.desk.chats import Chats
from news2alert.desk.mail import Mail
from news2alert.desk.store import DeskStore
from news2alert.storage import Storage

NOW = datetime(2026, 12, 23, 6, 0, tzinfo=UTC)
GOOGLE = dict(sign_in=True, google_client_id="id", google_client_secret="secret")


@pytest.fixture
async def storage(database_url):
    async with Storage.open(database_url, "real") as found:
        yield found


@pytest.fixture
def vouched(monkeypatch):
    """Google says that whoever comes back with this code owns that address."""

    async def email(code, *_):
        return {"ana": "ana@example.com", "ben": "ben@example.com"}.get(code)

    monkeypatch.setattr(api, "google_email", email)


async def through_google(client, who: str):
    await client.get("/api/auth/google")
    return await client.get(f"/api/auth/google/back?code={who}&state={client.cookies['news2alert-state']}")


async def before_the_check(system, email: str, password: str) -> int:
    """An account from a version that did not look at the address."""
    made = await Accounts(system.storage).create(email, password)
    await system.storage.pool.execute("ALTER TABLE real.accounts DROP COLUMN proven")
    await system.storage._create_tables()
    return made


async def test_without_a_way_to_check_addresses_there_are_no_new_accounts(database_url, redis_url):
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana, visitor(system) as ben:
        assert (await ana.post("/api/auth/sign-up", json=ANA)).status_code == 200  # the owner, on this computer
        refused = await ben.post("/api/auth/sign-up", json=BEN)
        assert refused.status_code == 403 and "cannot check" in refused.json()["detail"]
        assert await Accounts(system.storage).count() == 1 and "set-cookie" not in refused.headers


async def test_with_google_alone_a_typed_address_is_not_enough(database_url, redis_url, vouched):
    async with running(database_url, redis_url, **GOOGLE) as system, visitor(system) as ana, visitor(system) as ben:
        await ana.post("/api/auth/sign-up", json=ANA)
        refused = await ben.post("/api/auth/sign-up", json=BEN)
        assert refused.status_code == 403 and "Google" in refused.json()["detail"]
        await through_google(ben, "ben")
        me = (await ben.get("/api/auth/me")).json()
        assert (me["email"], me["confirmed"], me["has_password"]) == ("ben@example.com", True, False)
        assert (await ben.get("/api/news")).status_code == 200


async def test_an_address_that_was_only_typed_can_still_be_taken_by_its_owner(database_url, redis_url, letters):  # noqa: F811
    async with running(database_url, redis_url, **MAIL) as system:
        async with visitor(system) as ana, visitor(system) as thief, visitor(system) as ben:
            await ana.post("/api/auth/sign-up", json=ANA)
            await thief.post("/api/auth/sign-up", json=BEN | {"password": "chosen by a thief"})
            for path in ("/api/news", "/api/desk", "/api/stories"):
                assert (await thief.get(path)).status_code == 403
            assert (await thief.post("/api/telegram/link")).status_code == 403
            assert (await ben.post("/api/auth/sign-up", json=BEN)).status_code == 200
            assert (await thief.get("/api/desk")).status_code == 401  # signed out
            _, text = await soon(lambda: len(letters) == 2 and letters[-1])
            assert (await ben.post("/api/auth/confirm", json={"code": code_in(text)})).status_code == 200
            assert (
                await thief.post("/api/auth/sign-in", json=BEN | {"password": "chosen by a thief"})
            ).status_code == 401
            assert (await ben.post("/api/auth/sign-up", json=BEN)).status_code == 409  # now it belongs to someone


async def test_accounts_from_before_must_show_their_address_once(database_url, redis_url, vouched):
    async with running(database_url, redis_url, **GOOGLE) as system, visitor(system) as ana, visitor(system) as ben:
        await ana.post("/api/auth/sign-up", json=ANA)
        old = await before_the_check(system, "ben@example.com", BEN["password"])
        await DeskStore(system.storage).change(lambda d: d.watchlist.append("TCS"), old)
        await Chats(system.storage).connect(old, 666, "Whoever made it")
        assert (await ana.get("/api/auth/me")).json()["confirmed"] is True  # the owner needs no check
        await ben.post("/api/auth/sign-in", json=BEN)
        assert (await ben.get("/api/auth/me")).json()["confirmed"] is False
        assert (await ben.get("/api/news")).status_code == 403
        await through_google(ben, "ben")
        assert (await ben.get("/api/desk")).json()["watchlist"] == ["TCS"]
        assert await Chats(system.storage).of(old) is None  # it may have been somebody else's phone
        assert (await ben.get("/api/auth/me")).json()["has_password"] is False


async def test_a_code_for_an_unproven_address_goes_only_to_that_address(database_url, redis_url, letters):  # noqa: F811
    async with running(database_url, redis_url, **MAIL) as system, visitor(system) as ana, visitor(system) as ben:
        await ana.post("/api/auth/sign-up", json=ANA)
        old = await before_the_check(system, "ben@example.com", "chosen by a thief")
        await Chats(system.storage).connect(old, 666, "The thief's phone")
        await ben.post("/api/auth/forgot", json={"email": "ben@example.com"})
        to, text = await soon(lambda: letters and letters[-1])
        assert to == "ben@example.com" and await system.bus.next_message(wait=0.3) is None
        await ben.post("/api/auth/sign-in", json={"email": "ben@example.com", "password": "chosen by a thief"})
        assert (await soon(lambda: len(letters) == 2 and letters[-1]))[0] == "ben@example.com"  # the page asks for it
        reset = {"email": "ben@example.com", "code": code_in(text), "password": NEW}
        assert (await ben.post("/api/auth/reset", json=reset)).status_code == 200
        assert (await ben.get("/api/auth/me")).json()["confirmed"] is True
        assert await Chats(system.storage).of(old) is None


async def test_typing_the_owners_address_makes_nobody_the_owner(database_url, redis_url):
    hosted = dict(sign_in=True, behind_proxy=True, hosted=True, owner_email="ana@example.com")
    async with running(database_url, redis_url, **hosted) as system:
        await Accounts(system.storage).create("ana@example.com", "chosen by a thief", proven=False)
    async with running(database_url, redis_url, **hosted) as system, visitor(system) as thief:
        door = {"X-Door": "web", "X-Visitor": "9.9.9.9"}
        await thief.post("/api/auth/sign-in", json=ANA | {"password": "chosen by a thief"}, headers=door)
        assert (await thief.get("/api/auth/me", headers=door)).json()["owner"] is False


async def test_google_leaves_the_password_of_a_proven_account_alone(database_url, redis_url, vouched):
    async with running(database_url, redis_url, **GOOGLE) as system, visitor(system) as ana, visitor(system) as ben:
        await ana.post("/api/auth/sign-up", json=ANA)
        await join(system, ben, BEN)
        await Chats(system.storage).connect(2, 777, "Ben")
        await through_google(ben, "ben")
        assert (await ben.get("/api/auth/me")).json()["has_password"] is True
        assert (await Chats(system.storage).of(2)).name == "Ben"


async def test_the_site_is_full_only_of_people_who_were_checked(database_url, redis_url, letters):  # noqa: F811
    async with running(database_url, redis_url, most_accounts=2, **MAIL) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA)
        for n in range(3):
            async with visitor(system) as other:
                made = await other.post("/api/auth/sign-up", json=BEN | {"email": f"typed{n}@example.com"})
                assert made.status_code == 200
        async with visitor(system) as ben, visitor(system) as late:
            await join(system, ben, BEN)
            assert (await late.post("/api/auth/sign-up", json=BEN | {"email": "late@example.com"})).status_code == 403


async def test_mail_can_go_over_https_where_a_host_blocks_mail_ports():
    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(201 if request.headers["api-key"] == "right" else 401)

    web = httpx.MockTransport(answer)
    mail = Mail("smtp", "site@example.com", "", "", key="right", web=web)
    assert mail.on and await mail.send("Your code is 12345678.", to="ben@example.com", subject="Your code") is True
    body = asked[0].content.decode()
    assert str(asked[0].url).startswith("https://") and "ben@example.com" in body and "12345678" in body
    assert await Mail("smtp", "site@example.com", "", "", key="wrong", web=web).send("x") is False
    await asyncio.sleep(0)


async def test_an_address_nobody_showed_to_be_theirs_goes_after_30_days_with_all_that_was_kept(
    database_url, redis_url, monkeypatch
):
    """The privacy page promises it. Where Google is the only way in, no password sign-up comes along to do it."""
    async with running(database_url, redis_url, **GOOGLE) as system:
        accounts, desks, chats = Accounts(system.storage), DeskStore(system.storage), Chats(system.storage)
        await accounts.create_owner("ana@example.com", None)
        old, proven = [
            await accounts.create(f"{n}@example.com", "a long password", n == "proven") for n in ("old", "proven")
        ]
        recent = await accounts.create("recent@example.com", "a long password")
        for n, account in enumerate((1, old, proven, recent)):
            await desks.change(lambda d: d.watchlist.append("TCS"), account)
            await chats.connect(account, 100 + n, "Ben")
        await system.storage.pool.execute(
            "UPDATE real.accounts SET created_at = now() - interval '31 days' WHERE id = ANY($1)", [1, old, proven]
        )
    async with running(database_url, redis_url, **GOOGLE) as system:  # the site starts again
        for table, column in (("accounts", "id"), ("desk", "id"), ("chats", "account")):
            rows = await system.storage.pool.fetch(f"SELECT {column} FROM real.{table} ORDER BY 1")
            assert [r[0] for r in rows] == [1, proven, recent], table
        # A copy that runs for weeks does it without a new start, also after the database was away for a moment.
        await system.storage.pool.execute(
            "UPDATE real.accounts SET created_at = now() - interval '31 days' WHERE id = $1", recent
        )
        service, tries, forget = system.app.state.service, [], Accounts.forget_unproven

        async def away_at_first(self):
            tries.append(1)
            if len(tries) == 1:
                raise ConnectionRefusedError
            await forget(self)

        monkeypatch.setattr(Accounts, "forget_unproven", away_at_first)
        daily = asyncio.create_task(service.forget_forever(every=0.01))
        async with asyncio.timeout(5):
            while await system.storage.pool.fetchval("SELECT count(*) FROM real.accounts") > 2:
                await asyncio.sleep(0.01)
        daily.cancel()
        assert len(tries) >= 2


async def test_an_old_password_checked_just_before_a_change_opens_no_session(storage):
    """Somebody who knows the old password must not slip in while it is being changed or removed."""
    accounts = Accounts(storage)
    await accounts.create_owner("ana@example.com", None)

    def meanwhile(change):
        slowly = accounts._slowly

        async def first_the_change(work, *args):
            accounts._slowly = slowly
            right = await slowly(work, *args)
            await change()
            return right

        accounts._slowly = first_the_change

    ben = await accounts.create("ben@example.com", "the old password", True)
    account, _ = await accounts.sign_in("ben@example.com", "the old password", NOW)
    assert account == ben
    meanwhile(lambda: accounts.set_password(ben, "the new password"))
    assert await accounts.sign_in("ben@example.com", "the old password", NOW) is None

    await accounts.create("riya@example.com", "typed by a thief", False)
    meanwhile(lambda: accounts.from_google("riya@example.com"))
    assert await accounts.sign_in("riya@example.com", "typed by a thief", NOW) is None
    assert await storage.pool.fetchval("SELECT count(*) FROM real.sessions") == 0


async def test_a_session_that_has_ended_can_neither_set_a_password_nor_confirm(storage):
    accounts = Accounts(storage)
    await accounts.create_owner("ana@example.com", None)
    ben = await accounts.create("ben@example.com", "a long password", False)
    token = await accounts.open_session(ben, NOW)
    await accounts.close_session(token)
    assert not await accounts.set_password(ben, "a thief's password", keep=token)
    assert not await accounts.prove(ben, token)
    assert await accounts.check("ben@example.com", "a long password") == ben and not await accounts.is_proven(ben)


def test_one_home_connection_counts_as_one_place():
    """An IPv6 connection has more addresses than anyone can count, so limits go by its network."""
    assert place("2409:40c2:1:2::1") == place("2409:40c2:1:2:ffff::9") != place("2409:40c2:1:3::1")
    assert place("::ffff:203.0.113.7") == place("203.0.113.7") == "203.0.113.7"
    assert place("unknown") == "unknown"
