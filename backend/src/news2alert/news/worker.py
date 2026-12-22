"""Collects news and posts, works out who and how, and passes them on. Runs apart from the price worker."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import httpx
import redis.exceptions
import structlog

from ..bus import Bus
from ..config import Settings
from ..gemini import Gemini
from ..market.clock import IST
from ..market.universe import priced
from ..providers.demo_pack import choose_pack
from ..storage import Storage
from .bluesky import KEEP as POST_LIFE
from .bluesky import SEARCH, parse_posts, searches
from .dates import DATE_FEEDS, EventStore, from_filing, parse_dates
from .dedupe import same_story
from .demo import DemoNews, recorded_item
from .feeds import SOURCES, FeedSpec, extra_feeds, parse_feed
from .flows import EVERY as FLOWS_EVERY
from .flows import PAGE, parse_flow
from .library import FINBERT, ROBERTA, TRAINING, Library
from .link import link
from .memory import news_store
from .models import NewsItem, NewsStatus, RawItem, Reading, SourceStatus, Tone
from .reader import Reader
from .routine import routine
from .scoring import Scorer
from .store import NewsStore

log = structlog.get_logger()

AGENT = "News2Alert/0.3 (personal dashboard; reads public feeds)"
LARGEST = 5_000_000
STATUS_TTL = 30
RECONNECT = 5
COMPARE = timedelta(hours=48)
RESCORE = timedelta(days=3)
LOOK_BACK = timedelta(days=60)
PAGE_OF_FILINGS = 500
RETRY_MODELS = 600
WEAKER = {"news": {"words", "small"}, "social": {"words", "small"}}
KINDS = {"news": ("news", "filing", "official"), "social": ("social",)}


def scoring_text(kind: str, title: str) -> str:
    """Leaves out the company name before a filing, and the "Simulated" label."""
    if kind == "filing":
        return title.partition(": ")[2] or title
    return title.removeprefix("Simulated: ")


class NewsDesk:
    """Everything between "a feed changed" and "the page shows it"."""

    def __init__(self):
        self.scorer = Scorer()
        self.sources: dict[str, SourceStatus] = {}
        self._labels: dict[str, str] = {}
        self._done: set[str] = set()
        self._lock = asyncio.Lock()
        self.store: NewsStore = None
        self.events: EventStore = None
        self.bus: Bus = None
        self.demo = False

    def add_source(self, name: str, label: str, every: float) -> None:
        self._labels[name] = label
        self.sources[name] = SourceStatus(name=name, label=label, state="waiting", every=max(1, round(every)))

    def mark(self, name: str, state: str, detail: str = "") -> None:
        if state == "down" and self.sources[name].state != "down":
            log.warning("news.source_down", source=name, detail=detail)
        update = {"state": state, "detail": detail, "checked_at": datetime.now(UTC)}
        self.sources[name] = self.sources[name].model_copy(update=update)

    async def take(self, raw: list[RawItem]) -> None:
        async with self._lock:  # two sources with one story must be handled one after the other
            waiting = {r.id: r for r in raw if r.id not in self._done}
            known = await self.store.known(list(waiting))
            self._done |= known
            new = [r for r in waiting.values() if r.id not in known]
            if not new:
                return
            kept, extra = [], {}
            recent = await self.store.find(kind="news", since=datetime.now(UTC) - COMPARE, limit=2000)
            for item in sorted(new, key=lambda r: r.published_at):
                links = link(item.title, social=item.kind == "social")
                symbols = links.symbols if item.symbols is None else item.symbols
                if not (symbols or links.market or item.market):
                    self._done.add(item.id)
                    continue
                if item.kind == "news" and not self.demo:
                    twin = next(
                        (n for n in (*kept, *recent) if n.kind == "news" and same_story(n.title, item.title)), None
                    )
                    if twin:
                        extra[item.id] = (twin.id, self._labels[item.source], item.published_at)
                        continue
                kept.append(self._unscored(item, symbols, links.market or (item.market and not symbols)))
            if kept:
                kept = await self._score(kept)
                await self.store.save(kept)
                await self.bus.publish_news(kept)
                await self.note_dates(kept)
            for twin in extra.values():
                if changed := await self.store.add_source(*twin):
                    await self.bus.publish_news([changed])
            self._done |= {i.id for i in kept} | set(extra)

    def _unscored(self, item: RawItem, symbols: tuple[str, ...], market: bool) -> NewsItem:
        return NewsItem(
            id=item.id, source=item.source, label=item.label or self._labels[item.source], kind=item.kind, title=item.title,
            url=item.url, author=item.author, published_at=item.published_at, seen_at=datetime.now(UTC),
            symbols=symbols, market=market, tone="NEUTRAL", confidence=0, score=0, model="words", reach=item.reach,
            author_days=item.author_days, routine=routine(item.title) if item.kind == "filing" else "",
            simulated=self.demo,
        )  # fmt: skip

    async def _score(self, items: list[NewsItem]) -> list[NewsItem]:
        pairs = [(i.kind, scoring_text(i.kind, i.title)) for i in items]
        results = await asyncio.to_thread(self.scorer.score, pairs)
        return [
            i.model_copy(
                update={
                    "tone": s.tone,
                    "confidence": s.confidence,
                    "score": s.score,
                    "model": s.model,
                    "promo": s.promo,
                }
            )
            for i, s in zip(items, results, strict=True)
        ]

    async def note_dates(self, items: list[NewsItem]) -> None:
        if not self.demo:
            await self.events.save([e for i in items if i.kind == "filing" for e in from_filing(i)])

    async def look_back(self) -> None:
        """Once for each database: filings stored by a version without the filter or the calendar."""
        if await self.store.done_at("look back"):
            return
        at, id = datetime.now(UTC) - LOOK_BACK, ""
        while filings := await self.store.filings(at, id, PAGE_OF_FILINGS):
            await self.store.sort_out(filings)
            await self.note_dates(filings)
            at, id = filings[-1].published_at, filings[-1].id
        await self.store.mark_done("look back", datetime.now(UTC))

    async def read(self, found: dict[str, dict[str, Reading | None]]) -> None:
        """Puts what Gemini found on the stories. None: the story is not about that share, so the link goes."""
        async with self._lock:
            changed = []
            for item in await self.store.some(list(found)):
                readings = {s: r for s in item.symbols if (r := found[item.id].get(s))}
                update = {"readings": readings, "symbols": tuple(readings)}
                if readings:
                    update |= max(readings.values(), key=lambda r: r.impact).as_tone()
                if len({r.tone for r in readings.values()}) > 1:
                    update |= {"tone": Tone.MIXED, "score": 0.0}  # good for one of its companies, bad for another
                changed.append(item.model_copy(update=update))
            if changed:
                await self.store.save(changed)
                await self.bus.publish_news(changed)

    async def start_over(self) -> None:
        async with self._lock:
            await self.store.clear()
            self._done.clear()

    async def rescore(self) -> None:
        """Gives recent items the better model that has just become ready."""
        async with self._lock:
            since = datetime.now(UTC) - RESCORE
            for group, kinds in KINDS.items():
                weaker = WEAKER[group] - {self.scorer.best(group)}
                items = await self.store.scored_by(weaker, kinds, since)
                for start in range(0, len(items), 50):
                    batch = await self._score(items[start : start + 50])
                    await self.store.save(batch)
                    await self.bus.publish_news(batch)


async def _get(client: httpx.AsyncClient, url: str, headers: dict, params: dict | None = None) -> httpx.Response:
    async with client.stream("GET", url, headers=headers, params=params) as answer:
        body = bytearray()
        async for chunk in answer.aiter_bytes():
            body += chunk
            if len(body) > LARGEST:
                raise ValueError("the answer is too large")
        return httpx.Response(answer.status_code, headers={"etag": answer.headers.get("etag", ""),
                              "last-modified": answer.headers.get("last-modified", "")}, content=bytes(body))  # fmt: skip


def _trouble(error: Exception) -> str:
    if isinstance(error, httpx.TimeoutException):
        return "No answer in time"
    if isinstance(error, httpx.HTTPError):
        return "Could not reach the site"
    return str(error)[:1].upper() + str(error)[1:]


async def _repeat(desk: NewsDesk, name: str, every: float, check: Callable[[], Awaitable[None]]) -> None:
    """Runs `check` on a rhythm. After failures it waits longer, up to 15 minutes, so a struggling site gets rest."""
    failures = 0
    while True:
        try:
            await check()
            failures = 0
            desk.mark(name, "up")
        except (httpx.HTTPError, ValueError) as error:
            failures += 1
            desk.mark(name, "down", _trouble(error))
        except (OSError, redis.exceptions.RedisError, asyncpg.PostgresError, asyncpg.InterfaceError):
            raise  # our own database or Redis; everything restarts
        except Exception:  # one odd feed must not stop the others
            failures += 1
            log.exception("news.source_failed", source=name)
            desk.mark(name, "down", "Its content could not be read")
        await asyncio.sleep(min(every * 2 ** min(failures, 10), 900) if failures else every)


async def watch_feed(desk: NewsDesk, client: httpx.AsyncClient, spec: FeedSpec) -> None:
    remembered: dict[str, str] = {}

    async def check() -> None:
        answer = await _get(client, spec.url, remembered)
        if answer.status_code == 304:
            return
        if answer.status_code != 200:
            raise ValueError(f"the site answered with error {answer.status_code}")
        if spec.kind == "dates":
            await desk.events.save(await asyncio.to_thread(parse_dates, answer.content, datetime.now(UTC)))
        else:
            await desk.take(await asyncio.to_thread(parse_feed, answer.content, spec, datetime.now(UTC)))
        remembered.clear()  # only after the items are safe, so nothing is skipped
        if answer.headers["etag"]:
            remembered["If-None-Match"] = answer.headers["etag"]
        if answer.headers["last-modified"]:
            remembered["If-Modified-Since"] = answer.headers["last-modified"]

    await _repeat(desk, spec.name, spec.every, check)


async def watch_posts(desk: NewsDesk, client: httpx.AsyncClient, url: str, every: float) -> None:
    words = searches()

    async def check() -> None:
        answer = await _get(client, url, {}, {"q": next(words), "limit": "25", "sort": "latest"})
        if answer.status_code != 200:
            raise ValueError(f"Bluesky answered with error {answer.status_code}")
        try:
            posts = answer.json()
        except ValueError as error:
            raise ValueError("Bluesky sent an unexpected answer") from error
        await desk.take(parse_posts(posts, datetime.now(UTC)))

    await _repeat(desk, "bluesky", every, check)


async def watch_flows(desk: NewsDesk, client: httpx.AsyncClient, bus: Bus, url: str, every: float) -> None:
    async def check() -> None:
        answer = await _get(client, url, {})
        if answer.status_code != 200:
            raise ValueError(f"NSDL answered with error {answer.status_code}")
        await bus.set_flow(parse_flow(answer.content.decode("utf-8", "replace")))

    await _repeat(desk, "nsdl", every, check)


async def run_news(
    settings: Settings,
    feeds: list[FeedSpec] | None = None,
    posts_url: str | None = None,
    posts_every: float = 20,
    status_every: float = 5,
    desk: NewsDesk | None = None,
    flows_url: str | None = None,
) -> None:
    desk = desk or NewsDesk()
    desk.demo = settings.data_mode == "demo"
    if feeds is None:
        flows_url = flows_url or PAGE
        feeds = [*SOURCES, *DATE_FEEDS, *extra_feeds(settings.extra_feeds)]
    models = [FINBERT, *([ROBERTA] if settings.bluesky else [])]
    library = Library(
        Path(settings.models_dir), desk.scorer, models, TRAINING, settings.download_models and not desk.demo
    )

    async with (
        Storage.open(settings.database_url.get_secret_value(), settings.namespace) as storage,
        Bus.open(settings.redis_url.get_secret_value(), settings.namespace) as bus,
        httpx.AsyncClient(headers={"User-Agent": AGENT}, timeout=20, follow_redirects=True, max_redirects=3) as client,
        asyncio.TaskGroup() as group,
    ):
        desk.store, desk.bus, desk.events = news_store(storage), bus, EventStore(storage)
        gemini = Gemini(settings, storage, bus)
        reader = Reader(gemini, desk)

        async def report() -> None:
            while True:
                today = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0)
                counts = await desk.store.counts(today)
                for name, status in desk.sources.items():
                    items, newest = counts.get(name, (0, None))
                    desk.sources[name] = status.model_copy(update={"items_today": items, "newest_at": newest})
                await bus.set_news_status(
                    NewsStatus(
                        sources=list(desk.sources.values()), models=library.status(), accuracy=library.accuracy,
                        reader=reader.status.model_copy(update={"used": await gemini.used()}),
                    ),
                    STATUS_TTL,
                )  # fmt: skip
                await asyncio.sleep(status_every)

        async def prepare_models() -> None:
            while not await library.prepare(desk.rescore):  # noqa: ASYNC110 (a retry, not a wait for an event)
                await asyncio.sleep(RETRY_MODELS)

        async def forget_posts() -> None:
            while True:
                await desk.store.erase_posts(datetime.now(UTC) - POST_LIFE)
                await asyncio.sleep(600)

        async def simulate() -> None:
            """Follows the clock of the replay, so a headline appears at its minute of the replayed day."""
            pack = await asyncio.to_thread(choose_pack, settings.demo_pack, Path(settings.recorded_dir), priced())
            news, waiting, last = DemoNews(), list(pack.headlines), None
            next_filler: datetime | None = None
            while True:
                desk.mark("demo", "up")
                if quotes := await bus.latest():
                    clock = max(q.event_time for q in quotes)
                    if last is not None and clock < last:
                        await desk.start_over()
                        waiting, next_filler = list(pack.headlines), None
                    last = clock
                    due = [h for h in waiting if h.published_at <= clock]
                    waiting = [h for h in waiting if h.published_at > clock]
                    items = [recorded_item(h) for h in due]
                    if pack.kind == "simulated" and (next_filler is None or clock >= next_filler):
                        items.append(news.next(clock))
                        next_filler = clock + timedelta(minutes=15)
                    await desk.take(items)
                await asyncio.sleep(min(1.0, 60 / settings.demo_speed))

        if desk.demo:
            await desk.store.clear()
            desk.add_source("demo", "Replayed news", max(1.0, 900 / settings.demo_speed))
            group.create_task(simulate())
        else:
            for spec in feeds:
                desk.add_source(spec.name, spec.label, spec.every)
                group.create_task(watch_feed(desk, client, spec))
            if settings.bluesky:
                desk.add_source("bluesky", "Bluesky", posts_every)
                group.create_task(watch_posts(desk, client, posts_url or SEARCH, posts_every))
            await desk.look_back()
            if flows_url:
                desk.add_source("nsdl", "NSDL, foreign investors", FLOWS_EVERY)
                group.create_task(watch_flows(desk, client, bus, flows_url, FLOWS_EVERY))
            group.create_task(forget_posts())
            group.create_task(reader.run())
        group.create_task(report())
        group.create_task(prepare_models())


async def run_news_forever(settings: Settings) -> None:
    log.info("news.start", data_mode=settings.data_mode)
    while True:
        try:
            await run_news(settings)
        except* (OSError, redis.exceptions.RedisError, asyncpg.PostgresError, asyncpg.InterfaceError) as group:
            log.warning("news.reconnecting", error=str(group.exceptions[0]), retry_seconds=RECONNECT)
        await asyncio.sleep(RECONNECT)
