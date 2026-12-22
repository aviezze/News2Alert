import asyncio
from datetime import timedelta

import httpx
import pytest
from conftest import OPEN_AT, make_news
from test_accounts import ANA, BEN, join, visitor
from test_api import running
from test_radar_api import shock
from test_visitors import story

from news2alert.config import Settings
from news2alert.desk.bot import Bot
from news2alert.desk.chats import Chats
from news2alert.desk.deliver import for_whom, story_text
from news2alert.desk.models import Desk, PhoneAlerts
from news2alert.news.store import NewsStore
from news2alert.radar.stories import StoryStore, find_stories

TOKEN = "123456:SECRET-token"


class Telegram:
    """Stands in for Telegram's servers."""

    def __init__(self):
        self.sent, self.updates, self.fail, self.seen = [], [], {}, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        import json

        method, body = request.url.path.rsplit("/", 1)[1], json.loads(request.content or b"{}")
        self.seen.append(method)
        if method in self.fail and self.fail[method]:
            code, extra = self.fail[method].pop(0)
            return httpx.Response(code, json={"ok": False, "error_code": code, "description": "no", **extra})
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"username": "News2Alert_tele_bot"}})
        if method == "getUpdates":
            waiting = [u for u in self.updates if u["update_id"] >= body.get("offset", 0)]
            return httpx.Response(200, json={"ok": True, "result": waiting})
        if method == "sendMessage":
            self.sent.append((body["chat_id"], body["text"]))
        return httpx.Response(200, json={"ok": True, "result": True})

    def says(self, chat: int, text: str, name="Ben", kind="private"):
        update = {"chat": {"id": chat, "type": kind, "first_name": name}, "from": {"first_name": name}, "text": text}
        self.updates.append({"update_id": len(self.updates) + 1, "message": update})


@pytest.fixture
def telegram():
    return Telegram()


def make_bot(system, telegram, database_url, redis_url) -> Bot:
    settings = Settings(_env_file=None, database_url=database_url, redis_url=redis_url, telegram_bot_token=TOKEN, sign_in=True,
                        site_address="https://n2a.example")  # fmt: skip
    client = httpx.AsyncClient(transport=httpx.MockTransport(telegram))
    return Bot(settings, system.storage, system.bus, client, now=lambda: OPEN_AT + timedelta(minutes=10), pause=0)


async def test_someone_connects_their_own_chat_from_the_site(database_url, redis_url, telegram):
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana, visitor(system) as ben:
        await ana.post("/api/auth/sign-up", json=ANA)
        await join(system, ben, BEN)
        assert (await ben.post("/api/telegram/link")).status_code == 409  # no bot is running yet
        bot = make_bot(system, telegram, database_url, redis_url)
        await bot.introduce()
        link = (await ben.post("/api/telegram/link")).json()["url"]
        assert link.startswith("https://t.me/News2Alert_tele_bot?start=")
        token = link.split("=")[1]
        telegram.says(555, f"/start {token}")
        await bot.read_once()
        assert telegram.sent[-1][0] == 555 and "ben@example.com" in telegram.sent[-1][1]
        desk = (await ben.get("/api/desk")).json()
        assert desk["chat"] == {"name": "Ben", "paused": False} and desk["bot"] == "News2Alert_tele_bot"
        assert (await ana.get("/api/desk")).json()["chat"] is None
        telegram.says(666, f"/start {token}", name="Thief")  # a link works once
        await bot.read_once()
        assert "Thief" not in str(await Chats(system.storage).of(2))
        assert (await ben.delete("/api/telegram")).json()["chat"] is None


async def test_the_bot_answers_its_commands(database_url, redis_url, telegram):
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana, visitor(system) as ben:
        await ana.post("/api/auth/sign-up", json=ANA)
        await join(system, ben, BEN)
        bot = make_bot(system, telegram, database_url, redis_url)
        await Chats(system.storage).connect(2, 555, "Ben")
        await NewsStore(system.storage).save([make_news("a", title="TCS wins a large deal", symbols=("TCS",))])
        await StoryStore(system.storage).save([story()])

        async def ask(text, chat=555, **kw):
            telegram.says(chat, text, **kw)
            await bot.read_once()
            return telegram.sent[-1][1]

        assert "https://n2a.example" in await ask("/start", chat=999)  # a stranger is sent to the site
        assert "https://n2a.example" in await ask("/list", chat=999)
        assert "Tata Consultancy" in await ask("/add tcs")
        assert "Infosys" in await ask("/add@News2Alert_tele_bot infosys")
        assert "not follow" in await ask("/add bitcoin")
        assert "Tata Consultancy" in await ask("/list")
        assert (await ben.get("/api/desk")).json()["watchlist"] == ["TCS", "INFY"]
        assert "Infosys" in await ask("/remove INFY")
        assert "TCS profit misses estimates" in await ask("/latest")
        assert "TCS wins a large deal" in await ask("/news TCS")
        await ask("/pause")
        assert (await Chats(system.storage).of(2)).paused
        await ask("/resume")
        assert not (await Chats(system.storage).of(2)).paused
        assert "/latest" in await ask("what is this")
        before = len(telegram.sent)
        telegram.says(-100, "/latest", kind="group")
        await bot.read_once()
        assert len(telegram.sent) == before  # it stays quiet in groups
        await ask("/disconnect")
        assert await Chats(system.storage).of(2) is None


async def test_messages_go_out_once_wait_when_told_and_stop_when_blocked(database_url, redis_url, telegram):
    async with running(database_url, redis_url, sign_in=True) as system:
        bot = make_bot(system, telegram, database_url, redis_url)
        chats = Chats(system.storage)
        await chats.connect(1, 555, "Ana")
        await chats.connect(2, 556, "Ben")
        telegram.fail["sendMessage"] = [(429, {"parameters": {"retry_after": 0}})]
        await system.bus.send_later(1, "hello", OPEN_AT)
        await bot.send_once(wait=0.05)
        assert telegram.sent == [(555, "hello")]
        await system.bus.send_later(1, "too old", OPEN_AT - timedelta(hours=2))
        await bot.send_once(wait=0.05)
        await chats.pause(1, True)
        await system.bus.send_later(1, "paused", OPEN_AT)
        await bot.send_once(wait=0.05)
        assert len(telegram.sent) == 1
        await system.bus.send_later(1, "a code", OPEN_AT, private=True)
        await bot.send_once(wait=0.05)
        assert telegram.sent[-1] == (555, "a code")  # a code still arrives while alerts are paused
        telegram.fail["sendMessage"] = [(403, {})]
        await system.bus.send_later(2, "hi", OPEN_AT)
        await bot.send_once(wait=0.05)
        assert await chats.of(2) is None  # they blocked the bot


async def test_the_bots_troubles_are_told_without_its_token(database_url, redis_url, telegram, capsys):
    async with running(database_url, redis_url, sign_in=True) as system, visitor(system) as ana:
        await ana.post("/api/auth/sign-up", json=ANA)
        bot = make_bot(system, telegram, database_url, redis_url)
        for code, words in ((401, "token"), (409, "Another program")):
            telegram.fail["getUpdates"] = [(code, {})]
            await bot.read_once()
            assert words in (await system.bus.bot_status()).problem

        def unreachable(request):
            raise httpx.ConnectError(f"cannot reach {request.url}")

        broken = make_bot(system, unreachable, database_url, redis_url)
        await broken.read_once()
        assert "reach" in (await system.bus.bot_status()).problem
        out = capsys.readouterr()
        assert "SECRET" not in out.out + out.err and "SECRET" not in (await ana.get("/api/desk")).text


def test_who_gets_what():
    desks = {1: Desk(), 2: Desk(watchlist=["INFY"], phone=PhoneAlerts(only_watchlist=True)),
             3: Desk(phone=PhoneAlerts(shocks_from="OFF")), 4: Desk(phone=PhoneAlerts(shocks_from="CRITICAL"))}  # fmt: skip
    assert for_whom(story(), desks) == [1]
    assert for_whom(story(symbol="INFY", severity="CRITICAL"), desks) == [1, 2, 4]
    assert for_whom(shock(severity="CRITICAL"), desks) == [1]  # price moves are the owner's alone


def test_a_visitors_message_has_no_price_and_no_advice():
    text = story_text(story(), "Tata Consultancy Services", "https://n2a.example")
    assert (
        "TCS profit misses estimates" in text
        and "Business Standard" in text
        and "https://n2a.example/stock/TCS" in text
    )
    assert "Not investment advice" in text and "₹" not in text
    assert not any(word in text.lower() for word in ("buy", "sell", "target"))


NOW = OPEN_AT + timedelta(hours=1)


def item(id, title, minutes=5, **kw):
    return make_news(id, title=title, published_at=NOW - timedelta(minutes=minutes), **kw)


def test_an_important_headline_raises_one_alert():
    items = [item("a", "TCS profit misses estimates in the third quarter"), item("b", "TCS opens a new office")]
    (found,) = find_stories("TCS", items, NOW, [], [])
    assert (found.id, found.severity, found.direction) == ("TCS:a", "MEDIUM", -1)
    assert found.title.startswith("TCS profit misses") and "expected" in found.reasons[0]
    assert find_stories("TCS", items, NOW, [], [found]) == []
    again = [*items, item("c", "TCS net profit misses street estimates", minutes=1)]
    assert find_stories("TCS", again, NOW, [], [found]) == []  # the same news from another paper
    worse = [*items, item("d", "SEBI bans TCS officials in fraud order", minutes=1)]
    assert [s.id for s in find_stories("TCS", worse, NOW, [], [found])] == ["TCS:d"]


def test_old_promotional_and_ordinary_news_stay_quiet():
    quiet = [item("a", "TCS profit misses estimates", minutes=200), item("b", "TCS fraud", promo=("sure profit",)),
             item("c", "TCS fraud says somebody", kind="social"), item("d", "TCS opens a new office")]  # fmt: skip
    assert find_stories("TCS", quiet, NOW, [], []) == []


def test_a_burst_of_posts_raises_an_alert_without_a_key_headline():
    items = [
        item(f"p{n}", f"TCS talk number {n} about something different {n * 7}", minutes=n, kind="social")
        for n in range(9)
    ]
    (found,) = find_stories("TCS", items, NOW, [0, 0, 1, 0, 0], [])
    assert found.severity == "MEDIUM" and "9 stories and posts in the last hour" in found.reasons[0]
    assert find_stories("TCS", items, NOW, [0, 0, 1, 0, 0], [found]) == []


async def test_a_new_alert_reaches_the_page_and_the_right_phones(database_url, redis_url):
    from news2alert.radar.worker import run_radar

    async with running(database_url, redis_url, sign_in=True) as system:
        chats = Chats(system.storage)
        await chats.connect(1, 555, "Ana")
        await chats.connect(2, 556, "Ben")
        from news2alert.desk.store import DeskStore

        await DeskStore(system.storage).change(lambda d: setattr(d, "phone", PhoneAlerts(brief=False)), 1)
        await DeskStore(system.storage).change(
            lambda d: setattr(d, "phone", PhoneAlerts(shocks_from="OFF", brief=False)), 2
        )
        await NewsStore(system.storage).save([item("a", "TCS profit misses estimates")])
        settings = Settings(_env_file=None, database_url=database_url, redis_url=redis_url)
        messages = system.bus.subscribe_shocks()
        waiting = asyncio.create_task(anext(messages))
        await asyncio.sleep(0.1)
        job = asyncio.create_task(run_radar(settings, None, now=lambda: NOW, every=0.05, symbols=["TCS"]))
        message = await asyncio.wait_for(waiting, 5)
        assert message.stories[0].id == "TCS:a"
        queued = await system.bus.next_message(wait=1)
        await asyncio.sleep(0.3)
        assert queued.account == 1 and "TCS profit misses estimates" in queued.text
        assert await system.bus.next_message(wait=0.05) is None  # once, and only to who wants it
        assert not job.done()
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)


async def test_unsent_messages_do_not_pile_up_when_no_bot_runs(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        for n in range(1100):
            await system.bus.send_later(1, str(n), OPEN_AT)
        key = "real:outbox"
        assert await system.bus.client.llen(key) == 1000 and 0 < await system.bus.client.ttl(key) <= 3600
        assert (await system.bus.next_message(wait=0.05)).text == "100"  # the oldest were dropped


async def test_newest_stories_come_first(database_url, redis_url):
    async with running(database_url, redis_url) as system:
        old, new = story("TCS:old", published_at=OPEN_AT - timedelta(hours=1)), story("TCS:new")
        await StoryStore(system.storage).save([new, old])
        assert [s["id"] for s in (await system.http.get("/api/stories")).json()] == ["TCS:new", "TCS:old"]
        front = (await system.http.get("/api/front")).json()
        assert front["names"] == {"TCS": "Tata Consultancy Services"}
