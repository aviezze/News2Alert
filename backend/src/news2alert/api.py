import asyncio
import hashlib
import ipaddress
import re
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

import asyncpg
import redis.exceptions
import structlog
from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import AwareDatetime, BaseModel, Field

from . import turns
from .bus import NEWS, Bus, Replay
from .config import Settings
from .desk import ask, lab
from .desk.accounts import OWNER, SESSION, Accounts, Person, google_address, google_email
from .desk.brief import Brief, BriefStore
from .desk.chats import Chats
from .desk.codes import IN_WORDS, LASTS, Codes
from .desk.mail import Mail
from .desk.models import MOST_RULES, DeskView, NewRule, PhoneAlerts, Rule
from .desk.site import LOCAL, Site
from .desk.store import DeskStore
from .freshness import is_showable
from .gemini import Gemini
from .market.clock import IST, MarketStatus, Session, market_status, phases
from .market.universe import instruments, priced, tracked
from .models import ProviderStatus, Quote, Update
from .news.dates import FAR, Event, EventStore
from .news.flows import Flow
from .news.memory import news_store
from .news.models import NewsItem, NewsStatus
from .news.tone import WINDOW, ToneSummary, summarise
from .radar.models import ActivityItem, RadarStatus, Shock, ShockMessage, StoryAlert
from .radar.rumours import KEEP as RUMOURS_FOR
from .radar.rumours import Rumour, RumourStore
from .radar.store import RadarStore
from .radar.stories import StoryStore
from .signals import views
from .signals.engine import Profile, Weights
from .signals.models import History, Result, Signals, Study
from .signals.store import SignalStore
from .storage import Storage

log = structlog.get_logger()

NO_REPLAY = 10.0
WEEK = timedelta(days=7)
MOST_NEWS = 200  # waiting for one slow page; the rest it can fetch
MOST_FEEDS = 12  # open pages of one person
WS_MAX_SIZE = 1 << 16  # bytes; a page sends only a tiny "still here", so incoming frames are capped hard
OPEN = re.compile(r"/api/(auth/.*|front)")  # without signing in
# What people other than the owner may ask for. Everything else is closed to them, so a new page is closed until it is
# added here. Prices, and whatever is worked out from prices, must never be.
VISITORS = re.compile(
    r"/api/(status|news|instruments|stories|rumours|calendar|briefs|ask|tones|stocks/[^/]+|desk(/(watchlist|phone|rules(/[^/]+)?))?"
    r"|telegram(/(link|test|paused))?)"
)
FOR_VISITORS = ("news_good", "news_bad")  # alerts that need no price
# Google's terms: an app for people in these countries may not use Gemini's free plan.
NO_FREE_GEMINI = frozenset(
    "AT BE BG CH CY CZ DE DK EE ES FI FR GB GR HR HU IE IS IT LI LT LU LV MT NL NO PL PT RO SE SI SK".split()
)
NOT_OFFERED = "News2Alert is not offered in your country, because the free plan of Gemini may not be used there."


class Phase(BaseModel):
    session: Session
    start: datetime
    end: datetime


class Day(BaseModel):
    """The trading day whose prices are on screen, and its sessions."""

    date: date
    phases: list[Phase]

    @classmethod
    def of(cls, moment: datetime) -> "Day":
        day = moment.astimezone(IST).date()
        return cls(date=day, phases=[Phase(session=s, start=a, end=b) for s, a, b in phases(day)])


class Status(BaseModel):
    data_mode: str
    market: MarketStatus
    day: Day
    worker_alive: bool
    providers: list[ProviderStatus]
    replay: Replay | None
    unavailable: dict[str, datetime | None]  # symbol: time of its last known price
    news: NewsStatus | None = None  # None: the news service is not running
    radar: RadarStatus | None = None  # None: the alert service is not running


class Snapshot(BaseModel):
    status: Status
    quotes: list[Quote]


class StockPage(BaseModel):
    symbol: str
    name: str
    sector: str
    kind: str
    groups: list[str]
    news_tone: ToneSummary
    social_tone: ToneSummary
    activity: ActivityItem | None  # None: not known yet


class Newest(BaseModel):
    title: str
    url: str | None
    label: str
    published_at: datetime


class ShareTone(BaseModel):
    symbol: str
    news: ToneSummary
    social: ToneSummary
    newest: Newest | None


class Front(BaseModel):
    """What someone sees before signing in."""

    shares: int
    names: dict[str, str]
    stories: list[StoryAlert]
    stories_today: int


class Client:
    """One open page. Keeps only the newest price per symbol, so a slow page never builds a backlog."""

    def __init__(self, account: int, full: bool):
        self.account, self.full = account, full
        self.pending: dict[str, Quote] = {}
        self.status: Status | None = None
        self.news: dict[str, NewsItem] = {}
        self.shocks: list[ShockMessage] = []
        self.wake = asyncio.Event()

    def add(self, quotes: list[Quote]) -> None:
        self.pending |= {q.symbol: q for q in quotes}
        self.wake.set()

    def add_news(self, items: list[NewsItem]) -> None:
        self.news |= {i.id: i for i in items}
        while len(self.news) > MOST_NEWS:
            self.news.pop(next(iter(self.news)))
        self.wake.set()

    def add_shocks(self, message: ShockMessage) -> None:
        self.shocks = [*self.shocks[-20:], message]
        self.wake.set()

    def set_status(self, status: Status) -> None:
        self.status = status
        self.wake.set()


class Service:
    def __init__(self, settings: Settings, bus: Bus, storage: Storage, now: Callable[[], datetime]):
        self.settings, self.bus, self.storage, self.now = settings, bus, storage, now
        self.news = news_store(storage)
        self.shocks = RadarStore(storage)
        self.signals = SignalStore(storage)
        self.desk = DeskStore(storage)
        self.accounts = Accounts(storage)
        self.chats, self.stories, self.rumours = Chats(storage), StoryStore(storage), RumourStore(storage)
        self.events = EventStore(storage)
        self.gemini, self.briefs = Gemini(settings, storage, bus, now), BriefStore(storage)
        self.codes = Codes(bus.client, settings.namespace)
        self.hidden = {h.strip().casefold() for h in settings.visitors_hide.split(",") if h.strip()}
        self.clients: set[Client] = set()
        self._max_age = timedelta(seconds=settings.max_quote_age_seconds)
        self._replay_age = timedelta(seconds=NO_REPLAY)

    def showable(self, quote: Quote) -> bool:
        return is_showable(quote, self.now(), self._max_age, self._replay_age)

    async def snapshot(self) -> Snapshot:
        worker = await self.bus.worker_status()
        if worker and worker.replay:
            self._replay_age = timedelta(seconds=worker.replay.max_silence)
        known = {q.symbol: q for q in await self.bus.latest()}
        shown = [q for q in known.values() if self.showable(q)]
        visible = {q.symbol for q in shown}
        status = Status(
            data_mode=self.settings.data_mode,
            market=market_status(self.now()),
            day=Day.of(max((q.event_time for q in shown), default=self.now())),
            worker_alive=worker is not None,
            providers=worker.providers if worker else [],
            replay=worker.replay if worker else None,
            unavailable={s: known[s].event_time if s in known else None for s in priced() if s not in visible},
            news=await self.bus.news_status(),
            radar=await self.bus.radar_status(),
        )
        return Snapshot(status=status, quotes=shown)

    async def sparklines(self) -> dict[str, list[tuple[int, float]]]:
        """Closing price of each finished minute, on the day of the price now shown."""
        quotes = {q.symbol: q for q in (await self.snapshot()).quotes}
        if not quotes:
            return {}
        day_start = {
            s: q.event_time.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
            for s, q in quotes.items()
        }
        until = max(q.event_time for q in quotes.values())
        found = {}
        for symbol, closes in (await self.storage.closes(list(quotes), min(day_start.values()), until)).items():
            first, last = (int(t.timestamp() * 1000) for t in (day_start[symbol], quotes[symbol].event_time))
            found[symbol] = [(at, close) for at, close in closes if first <= at <= last - 60_000]
        return found

    async def moment(self) -> datetime:
        """Now, or the clock of the replay in DEMO."""
        if self.settings.data_mode == "demo":
            return max((q.event_time for q in await self.bus.latest()), default=self.now())
        return self.now()

    async def recent_shocks(self, symbol: str | None) -> list[Shock]:
        return await self.shocks.recent(since=await self.moment() - WEEK, symbol=symbol)

    async def stock_page(self, symbol: str, full: bool) -> StockPage:
        about = next(i for i in instruments() if i.symbol == symbol)
        moment, radar = await self.moment(), await self.bus.radar_status()
        found = await self.news.find(symbol=symbol, since=moment - WINDOW, limit=1000)
        items = [i.about(symbol) for i in self.visible(found, full)]
        return StockPage(
            symbol=symbol,
            name=about.name,
            sector=about.sector,
            kind=about.kind,
            groups=sorted(about.groups),
            news_tone=summarise([i for i in items if i.kind != "social"], moment),
            social_tone=summarise([i for i in items if i.kind == "social"], moment),
            activity=next((a for a in radar.activity if a.symbol == symbol), None) if radar and full else None,
        )

    async def relay_forever(self, messages: Callable, relay: Callable) -> None:
        while True:
            try:
                async for message in messages():
                    relay(message)
            except (redis.exceptions.RedisError, OSError) as error:
                log.warning("api.redis_lost", error=str(error))
            await asyncio.sleep(1)

    def visible(self, items: list, full: bool) -> list:
        """News items or news alerts, without the sources that only the owner may see."""
        return items if full or not self.hidden else [i for i in items if i.label.casefold() not in self.hidden]

    def for_visitors(self, status: Status) -> Status:
        """Says nothing about prices, not even which ones are missing."""
        return status.model_copy(
            update={"worker_alive": True, "providers": [], "replay": None, "unavailable": {}, "radar": None}
        )

    def relay_news(self, items: list[NewsItem]) -> None:
        for client in self.clients:
            if shown := self.visible(items, client.full):
                client.add_news(shown)

    def relay_shocks(self, message: ShockMessage) -> None:
        for client in self.clients:
            notes = [n for n in message.notes if n.owner == client.account]
            stories = self.visible(message.stories, client.full)
            moves = message.items if client.full else []
            if moves or notes or stories:
                client.add_shocks(ShockMessage(items=moves, alert=message.alert, notes=notes, stories=stories))

    async def tones(self, full: bool) -> list[ShareTone]:
        moment = await self.moment()
        shares = [i.symbol for i in instruments() if i.kind == "equity" and i.symbol in tracked()]
        about = await self.news.by_symbol(shares, moment - WINDOW)
        found = []
        for symbol in shares:
            items = self.visible(about.get(symbol, []), full)
            told = [i for i in items if i.kind != "social"]
            newest = max(told, key=lambda i: i.published_at, default=None)
            found.append(
                ShareTone(
                    symbol=symbol,
                    news=summarise(told, moment),
                    social=summarise([i for i in items if i.kind == "social"], moment),
                    newest=Newest(**newest.model_dump(include=set(Newest.model_fields))) if newest else None,
                )
            )
        return found

    def relay_prices(self, update: Update) -> None:
        quotes = [q for q in update.quotes if self.showable(q)]
        if quotes:
            for client in self.clients:
                if client.full:
                    client.add(quotes)

    async def forget_forever(self, every: float = 86_400) -> None:
        """Once a day, for a copy that runs for weeks. At a start it has been done already."""
        while True:
            await asyncio.sleep(every)
            try:
                await self.accounts.forget_unproven()
            except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError) as error:
                log.warning("api.not_forgotten", error=str(error))

    async def report_forever(self, every: float) -> None:
        while True:
            if self.clients:
                try:
                    with turns.answering():
                        status = (await self.snapshot()).status
                except (redis.exceptions.RedisError, OSError):
                    status = self.blind_status()
                public = self.for_visitors(status)
                for client in self.clients:
                    client.set_status(status if client.full else public)
            await asyncio.sleep(every)

    def blind_status(self) -> Status:
        """What the page is told when Redis is gone: nothing can be trusted."""
        return Status(
            data_mode=self.settings.data_mode,
            market=market_status(self.now()),
            day=Day.of(self.now()),
            worker_alive=False,
            providers=[],
            replay=None,
            unavailable=dict.fromkeys(priced()),
        )


class Credentials(BaseModel):
    email: str = Field(max_length=200, pattern=r"^\s*[^@\s]+@[^@\s]+\.[^@\s]+\s*$")
    password: str = Field(min_length=10, max_length=200)

    @property
    def address(self) -> str:
        return self.email.strip().lower()


class NewAccount(Credentials):
    owner_code: str = Field("", max_length=100)


class Address(BaseModel):
    email: str = Field(max_length=200)


class Code(BaseModel):
    code: str = Field(max_length=20)


class Reset(Credentials, Code):
    pass


class NewPassword(BaseModel):
    old: str = Field("", max_length=200)
    new: str = Field(min_length=10, max_length=200)


class Goodbye(BaseModel):
    password: str = Field("", max_length=200)


class Paused(BaseModel):
    paused: bool


class Me(BaseModel):
    needed: bool  # whether this copy asks people to sign in
    first: bool  # nobody has an account yet
    ready: bool  # an account can be made from where the reader is
    email: str | None = None
    owner: bool = False
    as_others: bool = False  # the owner, looking at the site as other people see it
    confirmed: bool = True
    has_password: bool = False
    google: bool = False
    mail: bool = False  # codes can be sent by email


NO_CHECK = "This site cannot check email addresses yet, so it takes no new accounts. Its owner can turn that on."
COOKIE = "news2alert"
AS_OTHERS = f"{COOKIE}-as-others"  # set by the owner's Account page. It only ever takes something away
TRIES, TRIES_FROM_ONE_PLACE, TRIES_WITHIN = 10, 60, 900  # wrong passwords; many people can share one address


class Question(BaseModel):
    symbol: str = Field(max_length=20)
    question: str = Field(min_length=3, max_length=300)


class Reply(ask.Given):
    left: int  # questions the reader still has today


class Candle(BaseModel):
    day: date
    open: float
    high: float
    low: float
    close: float


class RateLimiter:
    def __init__(self, per_minute: int):
        self._limit, self._minute, self._hits = per_minute, None, {}

    def allow(self, client: str, now: datetime) -> bool:
        minute = now.replace(second=0, microsecond=0)
        if minute != self._minute:
            self._minute, self._hits = minute, {}
        self._hits[client] = self._hits.get(client, 0) + 1
        return self._hits[client] <= self._limit


def place(address: str) -> str:
    """One home connection is one place. With IPv6 it can use any number of addresses, so its network counts."""
    try:
        found = ipaddress.ip_address(address)
    except ValueError:
        return address
    if found.version == 4:
        return str(found)
    return str(found.ipv4_mapped or ipaddress.ip_network((found, 64), strict=False))


def create_app(
    settings: Settings | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    status_every: float = 5.0,
    flush_every: float = 0.25,
    auth_recheck_every: float = 30.0,
) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with (
            Storage.open(settings.database_url.get_secret_value(), settings.namespace) as storage,
            Bus.open(settings.redis_url.get_secret_value(), settings.namespace) as bus,
        ):
            app.state.service = service = Service(settings, bus, storage, now)
            if settings.hosted:
                await service.accounts.keep_owner_free()
                if email := settings.owner_email.strip().lower():
                    log.info("api.owner", found=await service.accounts.make_owner(email))
            await service.accounts.forget_unproven()
            tasks = [
                asyncio.create_task(service.forget_forever()),
                asyncio.create_task(service.relay_forever(bus.subscribe, service.relay_prices)),
                asyncio.create_task(service.relay_forever(bus.subscribe_news, service.relay_news)),
                asyncio.create_task(service.relay_forever(bus.subscribe_shocks, service.relay_shocks)),
                asyncio.create_task(service.report_forever(status_every)),
            ]
            yield
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    docs = {} if not settings.behind_proxy else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title="News2Alert", lifespan=lifespan, **docs)
    post = Mail.of(settings)
    site = Site(settings.site_address, settings.tunnel_status)
    errands: set[asyncio.Task] = set()

    def later(work) -> None:
        """Sends a letter without making the page wait, and without its delay telling whether an account exists."""
        task = asyncio.create_task(work)
        errands.add(task)
        task.add_done_callback(errands.discard)

    limiter = RateLimiter(settings.rate_limit_per_minute)

    def door(request: Request | WebSocket) -> str:
        """How the request came in: local (this computer), tunnel or web. Caddy writes it over whatever was sent."""
        return request.headers.get("x-door", "") if settings.behind_proxy else "local"

    def caller(request: Request) -> str:
        host = request.client.host if request.client else "unknown"
        return place(request.headers.get("x-visitor") or host if settings.behind_proxy else host)

    def not_offered(request: Request) -> bool:
        return app.state.service.gemini.on and request.headers.get("cf-ipcountry") in NO_FREE_GEMINI

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.scope["path"]  # the one that picks the function; request.url also depends on the Host header
        if path != "/health" and not limiter.allow(caller(request), now()):
            return JSONResponse({"detail": "Too many requests. Try again in a minute."}, status_code=429)
        if not settings.sign_in and door(request) != "local":
            return JSONResponse({"detail": "This copy is not shared."}, status_code=403)
        private = path.startswith("/api/") and not OPEN.fullmatch(path)
        if settings.sign_in and private and request.method != "OPTIONS":
            found = await person(request.cookies)
            if found is None:
                return JSONResponse({"detail": "Sign in first."}, status_code=401)
            if not found.confirmed:
                return JSONResponse({"detail": "Confirm your email first."}, status_code=403)
            if not_offered(request):
                return JSONResponse({"detail": NOT_OFFERED}, status_code=403)
            if not sees_all(request, found.id) and not VISITORS.fullmatch(path):
                return JSONResponse({"detail": "Only the owner of this site can see this."}, status_code=403)
            request.state.person = found
        with turns.answering():
            return await call_next(request)

    async def person(cookies) -> Person | None:
        return await app.state.service.accounts.who(cookies.get(COOKIE), now())

    def sees_all(request: Request | WebSocket, account: int) -> bool:
        """Prices and signals are for the owner alone, who can also look at the site as other people see it."""
        return account == OWNER and not (settings.sign_in and AS_OTHERS in request.cookies)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(redis.exceptions.RedisError)
    @app.exception_handler(OSError)
    async def store_down(request: Request, error: Exception):
        return JSONResponse({"detail": "Data unavailable. The price store is not reachable."}, status_code=503)

    def service() -> Service:
        return app.state.service

    async def owner(request: Request) -> int:
        """The number of the account that asks."""
        return request.state.person.id if settings.sign_in else OWNER

    Owner = Annotated[int, Depends(owner)]

    async def full(request: Request, owner: Owner) -> bool:
        return sees_all(request, owner)

    Full = Annotated[bool, Depends(full)]

    def from_here(origin: str | None, host: str | None) -> bool:
        """Whether a page of this very site asks, and not another site open in the same browser."""
        if not origin:
            return False
        if origin in settings.allowed_origins:
            return True
        same = urlsplit(origin).netloc == host and bool(host)
        return same and (settings.sign_in or urlsplit(origin).hostname in LOCAL)

    def own_page(request: Request) -> None:
        if not from_here(request.headers.get("origin"), request.headers.get("host")):
            raise HTTPException(403, "Changes can only be made from the site itself.")

    @app.get("/health")
    async def health():
        async def check(call) -> str:
            try:
                await asyncio.wait_for(call, 2)
                return "ok"
            except Exception:
                return "down"

        report = {
            "database": await check(service().storage.ping()),
            "redis": await check(service().bus.client.ping()),
            "worker": "down",
            "prices": "down",
            "data_mode": settings.data_mode,
        }
        if report["redis"] == "ok" and (worker := await service().bus.worker_status()):
            report["worker"] = "ok"
            if any(p.state == "up" for p in worker.providers):
                report["prices"] = "ok"
        broken = "down" in (report["database"], report["redis"], report["worker"])
        status = "down" if broken else "ok" if report["prices"] == "ok" else "degraded"
        return JSONResponse({"status": status, **report}, status_code=503 if broken else 200)

    @app.get("/api/status")
    async def status(full: Full) -> Status:
        found = (await service().snapshot()).status
        return found if full else service().for_visitors(found)

    @app.get("/api/quotes")
    async def quotes() -> Snapshot:
        return await service().snapshot()

    @app.get("/api/sparklines")
    async def sparklines() -> JSONResponse:
        return JSONResponse(await service().sparklines())  # thousands of points: checking each one again takes long

    def check(symbol: str) -> str:
        if symbol not in tracked():
            raise HTTPException(404, "This app does not follow that symbol.")
        return symbol

    @app.get("/api/stocks/{symbol}")
    async def stock(symbol: str, full: Full) -> StockPage:
        return await service().stock_page(check(symbol), full)

    @app.get("/api/shocks")
    async def shocks(symbol: str | None = None) -> list[Shock]:
        return await service().recent_shocks(check(symbol) if symbol is not None else None)

    allowed = {e.strip().lower() for e in settings.allowed_emails.split(",") if e.strip()}
    google = bool(settings.google_client_id and settings.google_client_secret.get_secret_value())
    back = f"{settings.site_address}/api/auth/google/back"

    async def let_in(request: Request, response, account: int, token: str | None = None):
        token = token or await service().accounts.open_session(account, now())
        safe = settings.behind_proxy and request.headers.get("x-forwarded-proto") == "https"
        response.set_cookie(
            COOKIE, token, max_age=int(SESSION.total_seconds()), httponly=True, samesite="lax", secure=safe
        )
        return response

    def sign_in_on() -> None:
        if not settings.sign_in:
            raise HTTPException(404, "This copy does not use sign-in.")

    entry = [Depends(sign_in_on), Depends(own_page)]

    async def signed_in(request: Request) -> Person:
        found = await person(request.cookies)
        if found is None:
            raise HTTPException(401, "Sign in first.")
        return found

    SignedIn = Annotated[Person, Depends(signed_in)]

    async def fewer(what: str, most: int, seconds: int, problem: str) -> None:
        if not await service().codes.within(what, most, seconds):
            raise HTTPException(429, problem)

    async def send_code(purpose: str, account: int, email: str) -> None:
        code = await service().codes.make(purpose, email)
        if code is None:
            return
        text = IN_WORDS.format(code=code)
        # The chat of an unproven account may be somebody else's, so there the code goes to the address alone.
        accounts, chats = service().accounts, service().chats
        if purpose == "reset" and await accounts.is_proven(account) and await chats.of(account):
            await service().bus.send_later(account, text, now(), private=True)
        if post.on:
            await post.send(text, to=email, subject="Your News2Alert code")

    @app.get("/api/auth/me")
    async def me(request: Request) -> Me:
        if not settings.sign_in:
            return Me(needed=False, first=False, ready=True, owner=True)
        first = not settings.hosted and await service().accounts.count() == 0
        found = await person(request.cookies)
        here = urlsplit(settings.site_address).netloc == request.headers.get("host")
        known = {}
        if found:
            full = sees_all(request, found.id)
            known = dict(email=found.email, owner=full, as_others=found.id == OWNER and not full, confirmed=found.confirmed,
                         has_password=await service().accounts.has_password(found.id))  # fmt: skip
        return Me(
            needed=True, first=first, ready=not first or door(request) == "local", google=google and here, mail=post.on,
            **known,
        )  # fmt: skip

    def may_start(request: Request, code: str) -> bool:
        """The first account owns the site. It is made on the computer that runs it, or with the code that
        deploy/server.sh shows to whoever put it on a server."""
        wanted = settings.owner_code.get_secret_value()
        return door(request) == "local" or (bool(wanted) and secrets.compare_digest(code.encode(), wanted.encode()))

    async def make_account(request: Request, email: str, password: str | None, code: str = "") -> int:
        if not_offered(request):
            raise HTTPException(403, NOT_OFFERED)
        if allowed and email not in allowed:
            raise HTTPException(403, "This email may not make an account here.")
        accounts = service().accounts
        if password is None and await accounts.by_email(email):
            return await accounts.from_google(email)
        count = await accounts.count()
        if count == 0 and not settings.hosted:
            if not may_start(request, code):
                raise HTTPException(403, "This site is not ready yet. Its owner has to set it up first.")
            made = await accounts.create_owner(email, password)
        elif password is not None and not post.on:
            raise HTTPException(403, "New accounts here are made with Google." if google else NO_CHECK)
        elif count >= settings.most_accounts:
            raise HTTPException(403, "This site is full, so it takes no new accounts now.")
        elif password is None:
            made = await accounts.from_google(email)
        else:
            made = await accounts.create(email, password)
        if made is None:
            raise HTTPException(409, "This email already has an account. Sign in, or choose “Forgot password”.")
        return made

    @app.post("/api/auth/sign-up", dependencies=entry)
    async def sign_up(request: Request, new: NewAccount):
        await fewer(f"sign-up:{caller(request)}", 30, 3600, "Too many new accounts from here. Try again in an hour.")
        account = await make_account(request, new.address, new.password, new.owner_code)
        if account != OWNER:
            later(send_code("confirm", account, new.address))
        return await let_in(request, JSONResponse({"email": new.address}), account)

    async def try_password(request: Request, email: str) -> None:
        """Counts the try before looking at it, so guesses sent all at once are counted too. It counts for each email
        and place together, so nobody can lock somebody else out."""
        here, codes = caller(request), service().codes
        one = await codes.within(f"tries:{email}:{here}", TRIES, TRIES_WITHIN)
        if not (await codes.within(f"tries:{here}", TRIES_FROM_ONE_PLACE, TRIES_WITHIN) and one):
            raise HTTPException(429, "Too many tries. Wait fifteen minutes, or choose “Forgot password”.")

    async def was_right(request: Request, email: str) -> None:
        await service().codes.forget(f"tries:{email}:{caller(request)}")
        await service().codes.give_back(f"tries:{caller(request)}")

    @app.post("/api/auth/sign-in", dependencies=entry)
    async def sign_in(request: Request, given: Credentials):
        await try_password(request, given.address)
        opened = await service().accounts.sign_in(given.address, given.password, now())
        if opened is None:
            raise HTTPException(401, "The email or the password is wrong.")
        account, token = opened
        await was_right(request, given.address)
        if not await service().accounts.is_proven(account):
            later(send_code("confirm", account, given.address))
        return await let_in(request, JSONResponse({"email": given.address}), account, token)

    @app.post("/api/auth/sign-out", dependencies=entry)
    async def sign_out(request: Request):
        if token := request.cookies.get(COOKIE):
            await service().accounts.close_session(token)
        response = JSONResponse({"email": None})
        response.delete_cookie(COOKIE)
        return response

    @app.post("/api/auth/confirm", dependencies=entry)
    async def confirm(request: Request, given: Code, who: SignedIn):
        if not await service().codes.check("confirm", who.email, given.code):
            raise HTTPException(400, "That code is wrong or too old.")
        accounts = service().accounts
        if not await accounts.prove(who.id, request.cookies.get(COOKIE)) and not await accounts.is_proven(who.id):
            raise HTTPException(401, "Sign in first.")
        return {"email": who.email}

    @app.post("/api/auth/confirm/again", dependencies=entry)
    async def confirm_again(who: SignedIn):
        if not who.confirmed:
            later(send_code("confirm", who.id, who.email))
        return {"minutes": LASTS // 60}

    @app.post("/api/auth/forgot", dependencies=entry)
    async def forgot(request: Request, given: Address):
        """Gives the same answer whether or not that email has an account."""
        await fewer(f"forgot:{caller(request)}", 30, LASTS, "Too many tries. Wait fifteen minutes.")
        email = given.email.strip().lower()
        account = await service().accounts.by_email(email)
        if account is not None:
            later(send_code("reset", account, email))
        return {"minutes": LASTS // 60}

    @app.post("/api/auth/reset", dependencies=entry)
    async def reset(request: Request, given: Reset):
        await fewer(f"reset:{caller(request)}", 40, LASTS, "Too many tries. Wait fifteen minutes.")
        accounts = service().accounts
        right = await service().codes.check("reset", given.address, given.code)
        account = await accounts.by_email(given.address) if right else None
        if account is None:
            raise HTTPException(400, "That code is wrong or too old.")
        await accounts.set_password(account, given.password)
        await accounts.prove(account)
        return await let_in(request, JSONResponse({"email": given.address}), account)

    async def right_password(request: Request, who: Person, password: str) -> None:
        """Asks for the password again before something that cannot be undone."""
        if not await service().accounts.has_password(who.id):
            return
        await try_password(request, who.email)
        if await service().accounts.check(who.email, password) != who.id:
            raise HTTPException(401, "Your present password is wrong.")
        await was_right(request, who.email)

    @app.post("/api/auth/password", dependencies=entry)
    async def change_password(request: Request, given: NewPassword, who: SignedIn):
        await right_password(request, who, given.old)
        if not await service().accounts.set_password(who.id, given.new, keep=request.cookies.get(COOKIE)):
            raise HTTPException(401, "Sign in first.")
        return {"email": who.email}

    @app.post("/api/auth/delete", dependencies=entry)
    async def delete_account(request: Request, given: Goodbye, who: SignedIn):
        if who.id == OWNER:
            raise HTTPException(409, "This is the owner's account. The site cannot run without it.")
        await right_password(request, who, given.password)
        await service().accounts.delete(who.id)
        response = JSONResponse({"email": None})
        response.delete_cookie(COOKIE)
        return response

    @app.get("/api/auth/google", dependencies=[Depends(sign_in_on)])
    async def ask_google(request: Request):
        if not google:
            raise HTTPException(404, "Google sign-in is not set up.")
        state = secrets.token_urlsafe(24)
        response = RedirectResponse(google_address(settings.google_client_id, back, state), 302)
        safe = settings.behind_proxy and request.headers.get("x-forwarded-proto") == "https"
        response.set_cookie(f"{COOKIE}-state", state, max_age=600, httponly=True, samesite="lax", secure=safe)
        return response

    @app.get("/api/auth/google/back", dependencies=[Depends(sign_in_on)])
    async def google_back(request: Request, code: str = "", state: str = ""):
        home, failed = settings.site_address, RedirectResponse(f"{settings.site_address}/?sign-in=failed", 302)
        kept = request.cookies.get(f"{COOKIE}-state", "")
        if not google or not code or not kept or not secrets.compare_digest(kept.encode(), state.encode()):
            return failed
        email = await google_email(
            code, settings.google_client_id, settings.google_client_secret.get_secret_value(), back
        )
        if email is None:
            return failed
        try:
            response = await let_in(request, RedirectResponse(home, 302), await make_account(request, email, None))
        except HTTPException:
            return failed
        response.delete_cookie(f"{COOKIE}-state")
        return response

    fronts: dict[str, tuple[datetime, Front]] = {}

    @app.get("/api/front")
    async def front() -> Front:
        """For people who have not signed in. Worked out twice a minute at most, however many ask."""
        if "now" not in fronts or now() - fronts["now"][0] > timedelta(seconds=30):
            week = service().visible(await service().stories.recent(now() - WEEK), full=False)
            today = now().astimezone(IST).date()
            fronts["now"] = (
                now(),
                Front(
                    shares=sum(i.kind == "equity" and i.symbol in tracked() for i in instruments()),
                    names={s.symbol: next(i.name for i in instruments() if i.symbol == s.symbol) for s in week[:6]},
                    stories=week[:6],
                    stories_today=sum(s.at.astimezone(IST).date() == today for s in week),
                ),
            )
        return fronts["now"][1]

    @app.get("/api/stories")
    async def stories(full: Full, symbol: str | None = None) -> list[StoryAlert]:
        found = await service().stories.recent(now() - WEEK, check(symbol) if symbol is not None else None)
        return service().visible(found, full)

    @app.get("/api/rumours")
    async def rumours(full: Full, symbol: str | None = None) -> list[Rumour]:
        found = await service().rumours.recent(now() - RUMOURS_FOR, check(symbol) if symbol is not None else None)
        shown = [r.model_copy(update={"reports": tuple(service().visible(list(r.reports), full))}) for r in found]
        return [r for r in shown if r.reports]

    @app.get("/api/calendar")
    async def calendar(symbol: str | None = None) -> list[Event]:
        """What companies have announced for the days ahead, and what was in the last two weeks."""
        today = now().astimezone(IST).date()
        about = check(symbol) if symbol is not None else None
        return await service().events.between(today - timedelta(days=14), today + FAR, about)

    @app.get("/api/briefs")
    async def briefs() -> list[Brief]:
        return await service().briefs.recent()

    @app.post("/api/ask", dependencies=[Depends(own_page)])
    async def ask_about(request: Request, given: Question, owner: Owner, full: Full) -> Reply:
        """Answered from stored news alone. No prices go into it, so everyone may ask."""
        symbol, s = check(given.symbol), service()
        # By email, not account number: deleting the account and making it again with the same address keeps the count.
        # Only a hash of the address is kept, and only for a day.
        who = hashlib.sha256((request.state.person.email if settings.sign_in else "owner").encode()).hexdigest()
        counted = f"ask:{who}:{now().astimezone(IST).date()}"
        await fewer(
            counted, ask.A_DAY, 86400, f"You have asked {ask.A_DAY} questions today. You can ask again tomorrow."
        )
        since, today = now() - timedelta(days=30), now().astimezone(IST).date()
        sources = ask.gather(
            s.visible([i.about(symbol) for i in await s.news.find(symbol=symbol, since=since, limit=80)], full),
            [r for r in await s.rumours.recent(since, symbol) if s.visible(list(r.reports), full)],
            await s.events.between(today - timedelta(days=14), today + FAR, symbol),
        )
        name = next(i.name for i in instruments() if i.symbol == symbol)
        found = await ask.answer(s.gemini, name, given.question, sources, s.bus.client, now)
        return Reply(**found.model_dump(), left=ask.A_DAY - await s.codes.counted(counted))

    tone_boards: dict[bool, tuple[datetime, list[ShareTone]]] = {}

    @app.get("/api/tones")
    async def tones(full: Full) -> list[ShareTone]:
        if full not in tone_boards or now() - tone_boards[full][0] > timedelta(seconds=20):
            tone_boards[full] = now(), await service().tones(full)
        return tone_boards[full][1]

    @app.get("/api/site")
    async def about_site() -> dict[str, str | int | None]:
        """For the owner: the address to give to other people, and how many have joined."""
        return {"address": await site.address(), "people": await service().accounts.count()}

    async def seen(owner: int) -> DeskView:
        desk, bot = await service().desk.get(owner), await service().bus.bot_status()
        return DeskView(
            **desk.model_dump(),
            chat=await service().chats.of(owner),
            bot=bot.username if bot else None,
            bot_problem=bot.problem if bot and owner == OWNER else "",
            email=post.on and owner == OWNER,
        )

    @app.get("/api/desk")
    async def desk(owner: Owner) -> DeskView:
        return await seen(owner)

    @app.put("/api/desk/watchlist", dependencies=[Depends(own_page)])
    async def set_watchlist(symbols: Annotated[list[str], Field(max_length=100)], owner: Owner) -> DeskView:
        chosen = list(dict.fromkeys(check(s) for s in symbols))
        await service().desk.change(lambda d: setattr(d, "watchlist", chosen), owner)
        return await seen(owner)

    @app.put("/api/desk/phone", dependencies=[Depends(own_page)])
    async def set_phone(phone: PhoneAlerts, owner: Owner) -> DeskView:
        await service().desk.change(lambda d: setattr(d, "phone", phone), owner)
        return await seen(owner)

    @app.post("/api/desk/rules", dependencies=[Depends(own_page)])
    async def add_rule(new: NewRule, owner: Owner, full: Full) -> DeskView:
        check(new.symbol)
        if not full and new.kind not in FOR_VISITORS:
            raise HTTPException(403, "Only the owner of this site can set alerts on prices.")
        if not new.kind.startswith("news") and new.symbol not in priced():
            raise HTTPException(400, "Prices are followed for the Nifty 50 only. Choose an alert on news.")
        rule = Rule(**new.model_dump(), id=uuid4().hex[:12], created_at=now())

        def add(d) -> None:
            if len(d.rules) >= MOST_RULES:
                raise HTTPException(409, f"There can be {MOST_RULES} alerts at most. Remove one first.")
            d.rules.append(rule)

        await service().desk.change(add, owner)
        return await seen(owner)

    @app.delete("/api/desk/rules/{rule}", dependencies=[Depends(own_page)])
    async def drop_rule(rule: str, owner: Owner) -> DeskView:
        def drop(d) -> None:
            d.rules = [r for r in d.rules if r.id != rule]

        await service().desk.change(drop, owner)
        return await seen(owner)

    @app.post("/api/telegram/link", dependencies=[Depends(own_page)])
    async def telegram_link(owner: Owner) -> dict[str, str]:
        bot = await service().bus.bot_status()
        if bot is None or bot.username is None:
            raise HTTPException(409, "The Telegram bot is not running now.")
        await fewer(f"link:{owner}", 20, 3600, "Too many tries. Wait an hour.")
        return {"url": f"https://t.me/{bot.username}?start={await service().codes.make_link(owner)}"}

    @app.post("/api/telegram/test", dependencies=[Depends(own_page)])
    async def telegram_test(owner: Owner) -> DeskView:
        await fewer(f"test:{owner}", 5, 300, "Wait a few minutes before the next test.")
        await service().bus.send_later(owner, "This is a test. Your alerts will look like this.", now(), private=True)
        return await seen(owner)

    @app.put("/api/telegram/paused", dependencies=[Depends(own_page)])
    async def telegram_paused(given: Paused, owner: Owner) -> DeskView:
        await service().chats.pause(owner, given.paused)
        return await seen(owner)

    @app.delete("/api/telegram", dependencies=[Depends(own_page)])
    async def telegram_off(owner: Owner) -> DeskView:
        await service().chats.disconnect(owner)
        return await seen(owner)

    @app.get("/api/flows")
    async def flows() -> Flow | None:
        """What foreign investors did, as NSDL last published it. None: not known."""
        return await service().bus.flow()

    @app.get("/api/candles")
    async def candles(symbol: str, days: Annotated[int, Query(ge=5, le=500)] = 65) -> list[Candle]:
        rows = await service().signals.daily(check(symbol))
        return [Candle(day=d, open=o, high=h, low=low, close=c) for d, o, h, low, c in rows[-days:]]

    @app.get("/api/lab")
    async def lag_lab(symbol: str | None = None) -> list[lab.LabRow]:
        until = await service().moment()
        shares = (
            [check(symbol)]
            if symbol
            else [i.symbol for i in instruments() if i.kind == "equity" and i.symbol in priced()]
        )
        stories = await service().news.by_symbol(shares, until - timedelta(days=60))
        found = []
        for share in shares:
            if items := stories.get(share):
                bars = await service().storage.bar_rows(share, "15m", until - timedelta(days=60), until)
                found.append(lab.cases(items, bars))
        return await asyncio.to_thread(lab.table, found)

    @app.get("/api/lab/first")
    async def who_was_first() -> lab.FirstReports:
        until = await service().moment()
        since = until - timedelta(days=60)
        indices = {i.symbol for i in instruments() if i.kind == "index"}
        stories = await service().news.by_symbol([s for s in priced() if s not in indices], since)
        bars = {s: await service().storage.bar_rows(s, "15m", since, until) for s in stories}
        return await asyncio.to_thread(lab.first_reports, stories, bars)

    @app.get("/api/signals")
    async def signals(profile: Profile = "moderate") -> Signals:
        return views.show(await service().signals.board(service().bus.client), profile)

    async def studied(symbol: str) -> Study:
        found = await service().signals.study(service().bus.client, check(symbol))
        if found is None:
            raise HTTPException(404, "There are not enough past prices for this share yet.")
        return found

    @app.get("/api/signals/{symbol}/history")
    async def signal_history(symbol: str, profile: Profile = "moderate") -> History:
        study = await studied(symbol)
        return views.history(study, await service().signals.scores(symbol), profile)

    @app.get("/api/backtest")
    async def backtest(
        symbol: str,
        years: Annotated[int, Query(ge=1, le=7)] = 3,
        chart: Annotated[float, Query(ge=0, le=100)] = 50,
        forecast: Annotated[float, Query(ge=0, le=100)] = 20,
        profile: Profile = "moderate",
    ) -> Result:
        study = await studied(symbol)
        return await asyncio.to_thread(views.test, study, years, Weights(chart, forecast), profile)

    @app.get("/api/news")
    async def news(
        full: Full,
        symbol: str | None = None,
        market: bool = False,
        kind: Literal["news", "filing", "official", "social"] | None = None,
        before: AwareDatetime | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        routine: bool = False,
    ) -> list[NewsItem]:
        if symbol is not None:
            check(symbol)
        found = await service().news.find(symbol, market, kind, before=before, limit=limit, routine=routine)
        return service().visible(found, full)

    @app.get("/api/instruments")
    async def list_instruments():
        order, with_prices = {symbol: i for i, symbol in enumerate(tracked())}, set(priced())
        rows = sorted((i for i in instruments() if i.symbol in order), key=lambda i: order[i.symbol])
        return [
            {
                "symbol": i.symbol,
                "name": i.name,
                "sector": i.sector,
                "kind": i.kind,
                "groups": sorted(i.groups),
                "priced": i.symbol in with_prices,
            }
            for i in rows
        ]

    @app.websocket("/ws")
    async def live(ws: WebSocket):
        origin = ws.headers.get("origin")
        found = await person(ws.cookies) if settings.sign_in else Person(OWNER, "", True)
        ours = (not origin or from_here(origin, ws.headers.get("host"))) and (settings.sign_in or door(ws) == "local")
        crowded = found and sum(c.account == found.id for c in service().clients) >= MOST_FEEDS
        if not ours or found is None or not found.confirmed or crowded:
            await ws.close(code=1008)
            return
        await ws.accept()
        client = Client(found.id, sees_all(ws, found.id))
        service().clients.add(client)

        async def send() -> None:
            last_check = asyncio.get_running_loop().time()
            with turns.answering():
                try:
                    snapshot = await service().snapshot()
                except (redis.exceptions.RedisError, OSError):
                    snapshot = Snapshot(status=service().blind_status(), quotes=[])
                if not client.full:
                    snapshot = Snapshot(status=service().for_visitors(snapshot.status), quotes=[])
                await ws.send_text('{"type":"snapshot",' + snapshot.model_dump_json()[1:])
            while True:
                await client.wake.wait()
                client.wake.clear()
                if settings.sign_in and asyncio.get_running_loop().time() - last_check >= auth_recheck_every:
                    last_check = asyncio.get_running_loop().time()
                    try:
                        ended = await person(ws.cookies) is None  # signed out, password changed elsewhere, or deleted
                    except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError):
                        ended = False  # the database is away for a moment; ask again next time
                    if ended:
                        await ws.close(code=1008)
                        return
                quotes, client.pending = list(client.pending.values()), {}
                report, client.status = client.status, None
                items, client.news = list(client.news.values()), {}
                shocks, client.shocks = client.shocks, []
                if quotes:
                    body = ",".join(q.model_dump_json() for q in quotes)
                    await ws.send_text(f'{{"type":"quotes","quotes":[{body}]}}')
                if items:
                    await ws.send_text(f'{{"type":"news","items":{NEWS.dump_json(items).decode()}}}')
                for message in shocks:
                    await ws.send_text('{"type":"shocks",' + message.model_dump_json()[1:])
                if report:
                    await ws.send_text(f'{{"type":"status","status":{report.model_dump_json()}}}')
                await asyncio.sleep(flush_every)

        sender = asyncio.create_task(send())
        try:
            while True:
                await ws.receive_text()  # the page sends nothing; this notices when it goes away
        except WebSocketDisconnect:
            pass
        finally:
            service().clients.discard(client)
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)

    return app
