"""The Telegram bot. One bot serves everyone; each person connects their own chat from the site."""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx
import redis.exceptions
import structlog

from ..bus import BotStatus, Bus
from ..config import Settings
from ..market.universe import instruments, look_up
from ..news.memory import news_store
from ..news.tone import WINDOW, summarise
from ..radar.stories import StoryStore
from ..storage import Storage
from .accounts import OWNER, Accounts
from .chats import Chats
from .codes import Codes
from .site import Site
from .store import DeskStore

log = structlog.get_logger()
logging.getLogger("httpx").setLevel(logging.WARNING)  # it would write the token, which is part of the address

PATIENCE = 50  # seconds Telegram may hold a question open
STATUS_TTL = 180
TOO_OLD = timedelta(hours=1)
A_MINUTE = 20  # questions from one chat
LONGEST = 3800
RECONNECT = 5
COMMANDS = {
    "list": "Your watchlist",
    "add": "Add a share, for example /add TCS",
    "remove": "Remove a share",
    "latest": "The newest news alerts",
    "news": "News about a share, for example /news INFY",
    "pause": "Stop alerts for now",
    "resume": "Start alerts again",
    "disconnect": "Disconnect this chat",
    "help": "What this bot can do",
}
TROUBLE = {
    401: "Telegram does not accept the bot's token. Copy it again from BotFather.",
    404: "Telegram does not accept the bot's token. Copy it again from BotFather.",
    409: "Another program is using this bot. Stop that program, or get a new token from BotFather with /revoke.",
}


class Trouble(Exception):
    def __init__(self, code: int, retry_after: float = 0):
        super().__init__(
            TROUBLE.get(code, "Telegram could not be reached." if code == 0 else f"Telegram error {code}.")
        )
        self.code, self.retry_after = code, retry_after


class Bot:
    def __init__(
        self,
        settings: Settings,
        storage: Storage,
        bus: Bus,
        client: httpx.AsyncClient,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        pause: float = 1,
    ):
        self.settings, self.bus, self.client, self.now, self.pause = settings, bus, client, now, pause
        self._base = f"{settings.telegram_api}/bot{settings.telegram_bot_token.get_secret_value()}"
        self.accounts, self.chats, self.desks = Accounts(storage), Chats(storage), DeskStore(storage)
        self.news, self.stories = news_store(storage), StoryStore(storage)
        self.codes = Codes(bus.client, settings.namespace)
        self.site = Site(settings.site_address, settings.tunnel_status)
        self.names = {i.symbol: i.name for i in instruments()}
        self.username: str | None = None
        self._offset, self._minute, self._asked = 0, None, {}
        self._hidden = {h.strip().casefold() for h in settings.visitors_hide.split(",") if h.strip()}

    async def call(self, method: str, **params):
        try:
            answer = await self.client.post(f"{self._base}/{method}", json=params, timeout=PATIENCE + 15)
            body = answer.json()
        except (httpx.HTTPError, ValueError):
            raise Trouble(0) from None  # the reason would hold the token
        if not body.get("ok"):
            raise Trouble(answer.status_code, body.get("parameters", {}).get("retry_after", 0))
        return body["result"]

    async def tell_status(self, problem: str = "") -> None:
        if problem:
            log.warning("bot.trouble", problem=problem)
        await self.bus.set_bot_status(BotStatus(username=self.username, problem=problem), STATUS_TTL)

    async def introduce(self) -> bool:
        try:
            await self.call("deleteWebhook")  # with a webhook set, the bot could not ask for its messages
            self.username = (await self.call("getMe"))["username"]
            await self.call("setMyCommands", commands=[{"command": c, "description": d} for c, d in COMMANDS.items()])
        except Trouble as trouble:
            await self.tell_status(str(trouble))
            return False
        await self.tell_status()
        return True

    async def say(self, chat: int, text: str) -> None:
        await self.call("sendMessage", chat_id=chat, text=text[:LONGEST], link_preview_options={"is_disabled": True})

    async def read_once(self) -> bool:
        """Answers everything that has been written to the bot. False: something is wrong."""
        try:
            updates = await self.call("getUpdates", offset=self._offset, timeout=PATIENCE, allowed_updates=["message"])
        except Trouble as trouble:
            await self.tell_status(str(trouble))
            return False
        for update in updates:
            self._offset = update["update_id"] + 1
            try:
                await self.hear(update.get("message") or {})
            except Trouble as trouble:
                log.warning("bot.no_answer", problem=str(trouble))
        await self.tell_status()
        return True

    async def hear(self, message: dict) -> None:
        about, text = message.get("chat", {}), message.get("text") or ""
        if about.get("type") != "private" or not self.allowed(about["id"]):
            return
        name = about.get("first_name") or about.get("username") or "your chat"
        await self.say(about["id"], await self.answer(about["id"], name, text))

    def allowed(self, chat: int) -> bool:
        minute = self.now().replace(second=0, microsecond=0)
        if minute != self._minute:
            self._minute, self._asked = minute, {}
        self._asked[chat] = self._asked.get(chat, 0) + 1
        return self._asked[chat] <= A_MINUTE

    async def where(self) -> str:
        address = await self.site.address()
        return f"Sign in at {address} and choose Connect Telegram on the Account page." if address else (
            "Sign in to the News2Alert site and choose Connect Telegram on the Account page."
        )  # fmt: skip

    async def answer(self, chat: int, name: str, text: str) -> str:
        command, _, rest = text.strip().partition(" ")
        command = command.split("@")[0].lower().lstrip("/") if command.startswith("/") else ""
        rest = rest.strip()
        if command == "start" and rest:
            return await self.connect(chat, name, rest)
        account = await self.chats.account_of(chat)
        if account is None:
            return f"News2Alert sends you news alerts for Indian shares. {await self.where()}"
        if command == "add":
            return await self.add(account, rest)
        if command == "remove":
            return await self.remove(account, rest)
        if command == "list":
            return await self.list(account)
        if command == "latest":
            return await self.latest(account)
        if command == "news":
            return await self.about(account, rest)
        if command in ("pause", "resume"):
            await self.chats.pause(account, command == "pause")
            return "Alerts are paused. Send /resume to start them again." if command == "pause" else "Alerts are on."
        if command == "disconnect":
            await self.chats.disconnect(account)
            return f"This chat is disconnected. You will get no more alerts here. {await self.where()}"
        lines = [f"/{c}  {d}" for c, d in COMMANDS.items()]
        return "\n".join(["I send you an alert when important news breaks.", "", *lines])

    async def connect(self, chat: int, name: str, token: str) -> str:
        account = await self.codes.follow_link(token)
        if account is None:
            return f"That link is used or too old. {await self.where()}"
        await self.chats.connect(account, chat, name)
        email = await self.accounts.email_of(account)
        return (
            f"Connected{f' to {email}' if email else ''}. Important news will arrive here.\n\n"
            "Add shares with /add TCS, or see everything I can do with /help."
        )

    async def add(self, account: int, words: str) -> str:
        share = look_up(words)
        if share is None:
            return (
                f"I do not follow “{words[:40]}”. I follow the Nifty 50, the Nifty Next 50 and the Nifty Midcap 100. "
                "Try a symbol such as TCS."
            )
        await self.desks.change(
            lambda d: d.watchlist.append(share.symbol) if share.symbol not in d.watchlist else None, account
        )
        return f"{share.name} is on your watchlist."

    async def remove(self, account: int, words: str) -> str:
        share = look_up(words)
        if share is None or share.symbol not in (await self.desks.get(account)).watchlist:
            return "That share is not on your watchlist. Send /list to see it."

        def drop(desk) -> None:
            desk.watchlist = [s for s in desk.watchlist if s != share.symbol]

        await self.desks.change(drop, account)
        return f"{share.name} is off your watchlist."

    async def list(self, account: int) -> str:
        desk = await self.desks.get(account)
        if not desk.watchlist:
            return "Your watchlist is empty. Add a share with /add TCS."
        note = (
            "You get alerts for these shares only." if desk.phone.only_watchlist else "You get alerts for all shares."
        )
        return "\n".join([*(self.names.get(s, s) for s in desk.watchlist), "", note])

    def shown(self, account: int, label: str) -> bool:
        return account == OWNER or label.casefold() not in self._hidden

    async def latest(self, account: int) -> str:
        found = [s for s in await self.stories.recent(self.now() - timedelta(days=3)) if self.shown(account, s.label)]
        if not found:
            return "No news alerts in the last three days."
        return "\n\n".join(
            f"{self.names.get(s.symbol, s.symbol)}\n“{s.title}”\n{s.label}{f': {s.url}' if s.url else ''}"
            for s in found[:5]
        )

    async def about(self, account: int, words: str) -> str:
        share = look_up(words)
        if share is None:
            return "Tell me which share, for example /news INFY."
        moment = self.now()
        items = await self.news.find(symbol=share.symbol, since=moment - WINDOW, limit=200)
        items = [i.about(share.symbol) for i in items if i.kind != "social" and self.shown(account, i.label)]
        if not items:
            return f"No news about {share.name} in the last two days."
        score = summarise(items, moment).score
        tone = (
            "too little to tell" if score is None else "good" if score > 0.12 else "bad" if score < -0.12 else "mixed"
        )
        head = f"{share.name}. News in the last two days: {tone}."
        return "\n\n".join([head, *(f"“{i.title}”\n{i.label}{f': {i.url}' if i.url else ''}" for i in items[:4])])

    async def send_once(self, wait: float) -> None:
        """Sends the next message in the queue, if there is one."""
        message = await self.bus.next_message(wait)
        if message is None or self.now() - message.at > TOO_OLD:
            return
        chat = await self.chats.of(message.account)
        if chat is None or (chat.paused and not message.private):
            return
        for _ in range(4):
            try:
                await self.say(chat.chat, message.text)
                return
            except Trouble as trouble:
                if trouble.code in (400, 403):  # they blocked the bot or deleted the chat
                    await self.chats.disconnect(message.account)
                    return
                log.warning("bot.not_sent", problem=str(trouble))
                await asyncio.sleep(max(trouble.retry_after, 3 * self.pause))

    async def listen(self) -> None:
        while not await self.introduce():  # noqa: ASYNC110 - it asks Telegram again
            await asyncio.sleep(30)
        log.info("bot.ready", username=self.username)
        while True:
            if not await self.read_once():
                await asyncio.sleep(20)

    async def deliver(self) -> None:
        while True:
            await self.send_once(wait=2)  # shorter than the 5 seconds after which the Redis client gives up
            await asyncio.sleep(0.05)  # Telegram allows about 30 messages a second


async def run_bot_forever(settings: Settings) -> None:
    if not settings.telegram_bot_token.get_secret_value():
        log.info("bot.off", reason="no TELEGRAM_BOT_TOKEN is set")
        await asyncio.Event().wait()
    while True:
        try:
            async with (
                Storage.open(settings.database_url.get_secret_value(), settings.namespace) as storage,
                Bus.open(settings.redis_url.get_secret_value(), settings.namespace) as bus,
                httpx.AsyncClient() as client,
                asyncio.TaskGroup() as group,
            ):
                bot = Bot(settings, storage, bus, client)
                group.create_task(bot.listen())
                group.create_task(bot.deliver())
        except* (OSError, redis.exceptions.RedisError, asyncpg.PostgresError, asyncpg.InterfaceError) as failed:
            log.warning("bot.reconnecting", error=type(failed.exceptions[0]).__name__, retry_seconds=RECONNECT)
        await asyncio.sleep(RECONNECT)


__all__ = ["Bot", "run_bot_forever"]
