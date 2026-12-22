"""Looks at every share twice a minute and says when one does something out of the ordinary.

Each pass goes through the whole day again from its stored minutes. That costs a fraction of a second, and it means
a restart, a late price or a better sentiment score needs no special handling.
"""

import asyncio
import math
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import asyncpg
import numpy as np
import redis.exceptions
import structlog

from .. import turns
from ..bus import Bus
from ..config import Settings
from ..desk.accounts import OWNER
from ..desk.brief import PARTS, SEND_WITHIN, BriefStore, build, due, since, text, write_overview
from ..desk.chats import Chats
from ..desk.deliver import for_whom, story_text
from ..desk.mail import Mail
from ..desk.models import Desk, Note
from ..desk.rules import fires, in_words
from ..desk.rules import ring as rang
from ..desk.site import Site
from ..desk.store import DeskStore
from ..gemini import Gemini
from ..market.clock import IST, Session, phases
from ..market.universe import INDICES, instruments, members, priced, tracked
from ..models import Bar, Quote
from ..news.dates import EventStore
from ..news.memory import news_store
from ..news.models import NewsItem
from ..news.tone import WINDOW as NEWS_WINDOW
from ..news.tone import summarise
from ..providers.demo_pack import Pack, choose_pack
from ..storage import Storage
from .activity import look
from .history import LOOK_BACK, History, Past, Provider, _carried, past_alerts, previous_trading_day, usual_of
from .models import ActivityItem, Cause, RadarStatus, Shock, ShockMessage, StoryAlert
from .news import HOUR, causes, read_news
from .pattern import WINDOW, PatternModel, windows
from .price import SLOT, SLOTS, Day, Reading, Usual, read
from .replay import past_of
from .rumours import KEEP as RUMOURS_FOR
from .rumours import Rumour, RumourStore, Status, trace, words
from .shocks import RANK, Assessment, Severity, assess, episodes
from .store import RadarStore
from .stories import StoryStore, find_stories, waits

log = structlog.get_logger()

INDEX = "NIFTY 50"
STEP = 5  # minutes
GEMINI_READS_WITHIN = timedelta(minutes=3)
STORY_RINGS_WITHIN = timedelta(minutes=90)  # a filing can take a while to reach its feed
AT_FIRST = timedelta(minutes=20)  # after a start, only really new stories ring
RING_WITHIN = timedelta(minutes=25)  # Yahoo's prices are about 15 minutes late
STATUS_TTL = 90
REPORTED = timedelta(hours=2)  # the news about a move comes at most this long after it began
RECONNECT = 5
MINUTES = SLOT * SLOTS


class Known(NamedTuple):
    past: Past
    usual: Usual


class Today(NamedTuple):
    opened: datetime
    last_close: datetime
    days: dict[str, Day]


def lay_out(quotes: list[Quote], bars: dict[str, list[Bar]]) -> Today | None:
    """The day on screen as minute prices, for every share that has them."""
    if not quotes:
        return None
    date_ = max(q.event_time for q in quotes).astimezone(IST).date()
    opened = next((start for session, start, _ in phases(date_) if session is Session.OPEN), None)
    if opened is None:
        return None
    before = previous_trading_day(date_)
    last_close = next(end for session, _, end in phases(before) if session is Session.OPEN)
    raw = {}
    for q in quotes:
        rows = [(int((b.ts - opened).total_seconds() // 60), b) for b in bars.get(q.symbol, [])]
        rows = [(minute, b) for minute, b in rows if 0 <= minute < MINUTES]
        if not rows or not q.prev_close or q.event_time.astimezone(IST).date() != date_:
            continue
        prices, volumes = np.full(rows[-1][0] + 1, np.nan), np.zeros(rows[-1][0] + 1)
        for minute, b in rows:
            prices[minute], volumes[minute] = b.close, b.volume or 0
        raw[q.symbol] = (q.prev_close, _carried(prices), volumes if any(b.volume for _, b in rows) else None)
    path = None
    if INDEX in raw:
        prev_close, prices, _ = raw[INDEX]
        path = np.full(MINUTES, np.nan)
        path[: len(prices)] = 100 * (prices / prev_close - 1)
        path = np.nan_to_num(_carried(path))
    days = {s: Day(*parts, None if s == INDEX else path) for s, parts in raw.items()}
    return Today(opened, last_close, days)


def answered(r: Rumour, now: datetime) -> StoryAlert:
    """The alert for a rumour that a filing has settled."""
    a = r.answer
    return StoryAlert(
        id=f"{r.id}:answer", symbol=r.symbol, severity=Severity.MEDIUM, direction=0, title=a.title, url=a.url,
        label=a.label, published_at=a.published_at, at=now, reasons=(words(r),),
    )  # fmt: skip


def _until(day: Day, minute: int) -> Day:
    return day._replace(prices=day.prices[:minute], volumes=None if day.volumes is None else day.volumes[:minute])


def usual_counts(stamps: list[datetime], at: datetime, first: datetime | None) -> list[int]:
    """Stories in the same hour on each of the past seven days that news was being collected. Weekends do not count."""
    counts = []
    for back in range(1, 8):
        end = at - timedelta(days=back)
        if first is not None and end - HOUR >= first and end.astimezone(IST).weekday() < 5:
            counts.append(sum(end - HOUR < s <= end for s in stamps))
    return counts


def follow(
    today: Today, symbol: str, usual: Usual, items: list[NewsItem], first_news: datetime | None, now: datetime
) -> tuple[list[tuple[datetime, Assessment]], Reading]:
    """The share's day, step by step, using at each step only what was known then."""
    day = today.days[symbol]
    stamps = [n.published_at for n in items if not n.promo]
    minutes = [*range(STEP, len(day.prices), STEP), len(day.prices)]
    moments = [(today.opened + timedelta(minutes=m), m) for m in minutes]
    # In the evening the prices stand still, but news can still arrive.
    if now > moments[-1][0] and now.astimezone(IST).date() == today.opened.astimezone(IST).date():
        moments.append((now, minutes[-1]))
    steps, reading = [], Reading()
    for at, minute in moments:
        reading = read(_until(day, minute), usual)
        heard = read_news(items, at, today.last_close, usual_counts(stamps, at, first_news)) if items else []
        steps.append((at, assess(reading, heard)))
    return steps, reading


def to_shocks(
    symbol: str, day: date, steps, items: list[NewsItem], last_close: datetime, simulated: bool
) -> list[Shock]:
    found = []
    for n, e in enumerate(episodes(steps), 1):
        # In the evening, news can still raise the score of a move whose price stopped long ago.
        moved = next((at for at, a in steps if at >= e.started_at and a.move == e.peak.move), e.peak_at)
        until = max(moved, min(e.ended_at or steps[-1][0], e.started_at + REPORTED))
        behind = causes(items, until, last_close)
        found.append(
            Shock(
                id=f"{symbol}:{day.isoformat()}:{n}",
                symbol=symbol,
                severity=e.severity,
                direction=e.direction,
                score=e.peak.score,
                move=round(e.peak.move, 2),
                started_at=e.started_at,
                peak_at=e.peak_at,
                ended_at=e.ended_at,
                reasons=e.peak.reasons,
                causes=tuple(
                    Cause(title=c.title, url=c.url, label=c.label, published_at=c.published_at) for c in behind
                ),
                simulated=simulated,
            )
        )
    return found


def _scaled(moves: np.ndarray, volumes: np.ndarray, usual: Usual) -> tuple[np.ndarray, np.ndarray]:
    slot_volume = np.diff(np.concatenate([[0], usual.volume]))
    with np.errstate(divide="ignore", invalid="ignore"):
        return moves / usual.burst, np.log((volumes + 1) / (slot_volume + 1))


def latest_window(day: Day, usual: Usual) -> np.ndarray | None:
    slots = len(day.prices) // SLOT
    if slots < WINDOW + 1 or day.volumes is None:
        return None
    ends = day.prices[SLOT - 1 : slots * SLOT : SLOT]
    moves = np.full(SLOTS, np.nan)
    moves[1:slots] = 100 * (ends[1:] / ends[:-1] - 1)
    volumes = np.full(SLOTS, np.nan)
    volumes[:slots] = day.volumes[: slots * SLOT].reshape(slots, SLOT).sum(axis=1)
    return np.stack(_scaled(moves, volumes, usual), axis=-1)[slots - WINDOW : slots]


class Radar:
    def __init__(self, symbols: list[str], simulated: bool):
        self.symbols, self.simulated = symbols, simulated
        self.known: dict[str, Known] = {}
        self.pattern: PatternModel | None = None
        self.record: tuple[int, float] | None = None

    def add(self, symbol: str, past: Past) -> None:
        if usual := usual_of(past):
            self.known[symbol] = Known(past, usual)

    def study(self) -> None:
        """After all histories are in: the pattern models, and how often the rules would have rung."""
        shares = {s: k for s, k in self.known.items() if s != INDEX}
        cuts = [
            windows(*_scaled(k.past.moves[-LOOK_BACK:], k.past.volumes[-LOOK_BACK:], k.usual))
            for k in shares.values()
            if len(k.past.days) and np.isfinite(k.usual.volume).all()
        ]
        if cuts:
            self.pattern = PatternModel.train(np.concatenate(cuts))
        self.record = past_alerts(
            {s: k.past for s, k in self.known.items()}, {s: k.usual for s, k in self.known.items()}, INDEX
        )

    def look(
        self, today: Today, news: dict[str, list[NewsItem]], first_news: datetime | None, now: datetime
    ) -> tuple[list[Shock], list[ActivityItem]]:
        shocks, activity = [], []
        for symbol in self.symbols:
            turns.after_pages()
            if symbol not in self.known or symbol not in today.days:
                continue
            usual, items = self.known[symbol].usual, news.get(symbol, [])
            steps, reading = follow(today, symbol, usual, items, first_news, now)
            shocks += to_shocks(
                symbol, today.opened.astimezone(IST).date(), steps, items, today.last_close, self.simulated
            )
            if symbol != INDEX:
                window = latest_window(today.days[symbol], usual) if self.pattern else None
                rarity = self.pattern.rarity(window) if window is not None else None
                seen = look(items, reading, now, rarity)
                activity.append(ActivityItem(symbol=symbol, score=seen.score, reasons=seen.reasons, posts=seen.posts))
        return shocks, sorted(activity, key=lambda a: (-a.score, a.symbol))


def changes(found: list[Shock], stored: dict[str, Shock], now: datetime) -> tuple[list[Shock], list[Shock]]:
    """What must be saved, and which of those should ring."""
    changed, ring = [], []
    for shock in found:
        old = stored.get(shock.id)
        if old:
            shock = shock.model_copy(update={"started_at": old.started_at})
        if shock == old:
            continue
        changed.append(shock)
        when = shock.started_at if old is None else shock.peak_at
        if (old is None or RANK[shock.severity] > RANK[old.severity]) and now - when <= RING_WITHIN:
            ring.append(shock)
    return changed, ring


async def learn_from_real_past(settings: Settings, radar: Radar, symbols: list[str], pack: Pack) -> None:
    """A recording of a real session is judged by the real days before it. Those are only read, never shown."""
    day = min(b.ts for b in pack.bars).astimezone(IST).date()
    async with Storage.open(settings.database_url.get_secret_value(), "real") as real:
        history = History(None, real, 0)
        for symbol in symbols:
            radar.add(symbol, await history.stored(symbol, day))


async def run_radar(
    settings: Settings,
    provider: Provider | None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    every: float = 30,
    pause: float = 3,
    symbols: list[str] | None = None,
) -> None:
    others = {i.symbol for i in INDICES} - {INDEX}
    # News is followed for more shares than prices are.
    heard_of = [s for s in symbols or tracked() if s not in others and s != INDEX]
    symbols = symbols or [s for s in priced() if s not in others]
    async with (
        Storage.open(settings.database_url.get_secret_value(), settings.namespace) as storage,
        Bus.open(settings.redis_url.get_secret_value(), settings.namespace) as bus,
        asyncio.TaskGroup() as group,
    ):
        demo, slow = settings.data_mode == "demo", settings.hosted
        radar = Radar(symbols, simulated=demo)
        store, news = RadarStore(storage), news_store(storage)
        history = History(provider, storage, pause)
        desk = DeskStore(storage)
        mail = Mail.of(settings)
        chats, stories, rumours = Chats(storage), StoryStore(storage), RumourStore(storage)
        site = Site(settings.site_address, settings.tunnel_status)
        hidden = {h.strip().casefold() for h in settings.visitors_hide.split(",") if h.strip()}
        names = {i.symbol: i.name for i in instruments()}
        activity: list[ActivityItem] = []
        checked: datetime | None = None
        learning = True

        async def report() -> None:
            days, rate = radar.record or (0, math.nan)
            await bus.set_radar_status(
                RadarStatus(
                    followed=len(symbols),
                    learned=len(radar.known),
                    learning=learning,
                    past_days=days,
                    past_alerts_per_day=None if math.isnan(rate) else round(rate, 1),
                    pattern_ready=radar.pattern is not None,
                    activity=activity,
                    checked_at=checked,
                ),
                max(STATUS_TTL, int(4 * every)),
            )

        async def study() -> None:
            """Learns each share's usual behaviour, and again on every new day."""
            nonlocal learning
            learned_on: date | None = None
            while True:
                quotes = await bus.latest()
                today = max((q.event_time for q in quotes), default=now()).astimezone(IST).date()
                if today != learned_on:
                    await storage.bring_back()
                    for symbol in symbols:
                        radar.add(symbol, await history.of(symbol, today))
                        await report()
                    await history.keep(today)
                    await asyncio.to_thread(radar.study)
                    learned_on = today
                    learning = False
                await asyncio.sleep(max(every, 1))

        async def look(moment: datetime) -> None:
            nonlocal activity, checked
            quotes = [q for q in await bus.latest() if q.symbol in symbols]
            if not quotes or not radar.known:
                return
            start = max(q.event_time for q in quotes).astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
            until = min(moment, start + timedelta(days=1)) if demo else start + timedelta(days=1)
            today = lay_out(quotes, await storage.day_bars(symbols, "1m", start, until))
            if today is None:
                return
            by_symbol = await news.by_symbol(symbols, moment - timedelta(days=8))
            first = await news.first_seen()
            found, activity = await asyncio.to_thread(radar.look, today, by_symbol, first, moment)
            stored = {s.id: s for s in await store.recent(since=start - timedelta(hours=1), limit=1000)}
            changed, ring = changes(found, stored, moment)
            if changed:
                await store.save(changed)
                for items, alert in (([s for s in changed if s not in ring], False), (ring, True)):
                    if items:
                        await bus.publish_shocks(ShockMessage(items=items, alert=alert))
            for shock in ring:
                await send_out(shock, in_words(shock, names[shock.symbol]))
            checked = moment

        async def send_out(alert: Shock | StoryAlert, text: str) -> None:
            """To every phone that wants it. The owner may also have set up email."""
            if demo:
                return  # a replay must never reach a phone
            desks = await desk.all()
            wanted = for_whom(alert, {a: desks.get(a, Desk()) for a in {OWNER, *await chats.listening()}})
            for account in wanted:
                if account == OWNER or not isinstance(alert, StoryAlert) or alert.label.casefold() not in hidden:
                    await send(account, text)

        async def send(account: int, text: str) -> None:
            await bus.send_later(account, text, now())
            if account == OWNER and mail.on:
                group.create_task(mail.send(text))

        async def watch_stories() -> None:
            """News alerts need no prices, so they run day and night."""
            shares = heard_of
            rings_within, seen, unread = AT_FIRST, None, False
            wait = GEMINI_READS_WITHIN if settings.gemini_api_key.get_secret_value() else timedelta(0)
            # The other 150 shares joined later. Before that day nobody counted their stories, so nothing is usual yet.
            await news.mark_done("150 more shares", now())
            joined = await news.done_at("150 more shares")
            large = {i.symbol for i in members("NIFTY50")}
            while True:
                if slow and seen == news.changes and not unread:  # nothing new to look at
                    await asyncio.sleep(5)
                    continue
                seen = news.changes
                moment = now()
                about = await news.by_symbol(shares, moment - timedelta(days=8))
                first = await news.first_seen()
                known = await stories.recent(moment - timedelta(hours=12), limit=1000)
                unread = any(waits(n, moment, wait) for items in about.values() for n in items)
                heard = await rumours.recent(moment - RUMOURS_FOR)

                def look_for() -> tuple[list[StoryAlert], list[Rumour], list[str]]:
                    found, new, gone = [], [], []
                    for symbol, items in about.items():  # noqa: B023 - used at once
                        turns.after_pages()
                        stamps = [n.published_at for n in items if not n.promo]
                        since = first if symbol in large else max(first, joined)  # noqa: B023
                        counts = usual_counts(stamps, moment, since)  # noqa: B023
                        before = [s for s in known if s.symbol == symbol]  # noqa: B023
                        found += find_stories(symbol, items, moment, counts, before, wait)  # noqa: B023
                    for symbol in shares:
                        mine = [r for r in heard if r.symbol == symbol]  # noqa: B023
                        changed, dropped = trace(symbol, about.get(symbol, []), mine, moment, wait)  # noqa: B023
                        new, gone = new + changed, gone + dropped
                    return found, new, gone

                found, new, gone = await asyncio.to_thread(look_for)
                if new or gone:
                    await rumours.save(new)
                    await rumours.drop(gone)
                    found += [answered(r, moment) for r in new if r.answer and r.status is not Status.UNCONFIRMED]
                if found:
                    await stories.save(found)
                    await bus.publish_shocks(ShockMessage(items=[], alert=False, stories=found))
                    address = await site.address()
                    for story in found:
                        if moment - story.published_at <= rings_within:
                            await send_out(story, story_text(story, names[story.symbol], address))
                rings_within = STORY_RINGS_WITHIN
                await asyncio.sleep(min(every, 15))

        async def write_briefs() -> None:
            """Once for each part of a trading day. One that is late, because the site slept, is shown but not sent."""
            briefs, gemini = BriefStore(storage), Gemini(settings, storage, bus, now)
            while True:
                await asyncio.sleep(min(6 * every, 120))  # after a start, the news has to come in first
                moment = now()
                part, day = due(moment), moment.astimezone(IST).date()
                if part is None or await briefs.has(day, part):
                    continue
                start = since(part, moment)
                about = await news.by_symbol(heard_of, start)
                about = {s: [i for i in items if i.label.casefold() not in hidden] for s, items in about.items()}
                told = [r for r in await rumours.recent(start) if r.reports[0].label.casefold() not in hidden]
                brief = build(
                    part, moment, about, told, await EventStore(storage).between(day, day + timedelta(days=7))
                )
                brief.overview = await write_overview(gemini, brief)
                await briefs.save(brief)
                if moment - datetime.combine(day, PARTS[part][0], IST) <= SEND_WITHIN:
                    desks, address = await desk.all(), await site.address()
                    for account in await chats.listening():
                        own = desks.get(account, Desk())
                        if own.phone.brief:
                            await bus.send_later(account, text(brief, own.watchlist, names, address), moment)

        async def check_rules() -> None:
            waiting = {
                owner: rules
                for owner, d in (await desk.all()).items()
                if (rules := [r for r in d.rules if not r.fired_at])
            }
            if not waiting:
                return
            quotes = {q.symbol: q for q in await bus.latest()}
            moment = max((q.event_time for q in quotes.values()), default=now()) if demo else now()
            about = await news.by_symbol(list({r.symbol for rs in waiting.values() for r in rs}), moment - NEWS_WINDOW)
            unusual = {a.symbol: a.score for a in activity}
            for owner, rules in waiting.items():
                said: dict[str, str] = {}
                for rule in rules:
                    tone = summarise([n for n in about.get(rule.symbol, []) if n.kind != "social"], moment).score
                    name, quote = names.get(rule.symbol, rule.symbol), quotes.get(rule.symbol)
                    if text := fires(rule, name, quote, tone, unusual.get(rule.symbol), demo):
                        said[rule.id] = text
                if said:
                    await tell(owner, said, moment)

        async def tell(owner: int, said: dict[str, str], moment: datetime) -> None:
            notes: list[Note] = []

            def mark(setup: Desk) -> None:
                for rule in setup.rules:
                    if rule.id in said and rule.fired_at is None:
                        rang(rule, said[rule.id], moment)
                        notes.append(Note(id=rule.id, owner=owner, symbol=rule.symbol, text=said[rule.id], at=moment))

            await desk.change(mark, owner)
            await bus.publish_shocks(ShockMessage(items=[], alert=False, notes=notes))
            for note in notes if not demo else []:
                await send(owner, note.text)

        async def watch_rules() -> None:
            while True:
                await check_rules()
                await asyncio.sleep(60 if slow else min(every, 10))

        group.create_task(watch_rules())

        async def watch() -> None:
            while True:
                await look(now())
                await report()
                await asyncio.sleep(every)

        async def watch_replay() -> None:
            """Demo: the clock is the replay's, and when the day starts again so do the alerts."""
            nonlocal learning
            pack = await asyncio.to_thread(choose_pack, settings.demo_pack, Path(settings.recorded_dir), priced())
            if pack.past:
                for symbol in set(symbols) & set(pack.past):
                    radar.add(symbol, past_of(pack, symbol))
            else:
                await learn_from_real_past(settings, radar, symbols, pack)
            learning = False
            await store.clear()
            last: datetime | None = None
            while True:
                quotes = await bus.latest()
                if quotes:
                    moment = max(q.event_time for q in quotes)
                    if last is not None and moment < last:
                        await store.clear()
                    last = moment
                    await look(moment)
                await report()
                await asyncio.sleep(every)

        if demo:
            group.create_task(watch_replay())
            return
        if settings.prices:
            group.create_task(study())
            group.create_task(watch())
        group.create_task(watch_stories())
        group.create_task(write_briefs())


async def run_radar_forever(settings: Settings) -> None:
    log.info("radar.start", data_mode=settings.data_mode)
    while True:
        try:
            if settings.data_mode == "demo":
                await run_radar(settings, None, every=1)
            elif not settings.prices:
                await run_radar(settings, None)
            else:
                from ..providers.yahoo import YahooProvider

                await run_radar(settings, YahooProvider(push=False, patient=True), every=90 if settings.hosted else 30)
        except* (OSError, redis.exceptions.RedisError, asyncpg.PostgresError, asyncpg.InterfaceError) as group:
            log.warning("radar.reconnecting", error=str(group.exceptions[0]), retry_seconds=RECONNECT)
        await asyncio.sleep(RECONNECT)
