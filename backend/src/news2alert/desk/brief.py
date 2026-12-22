"""A short brief on every trading day at 8:45 am and 4:30 pm: what mattered since the last one, from stored news.

The lists are put together by fixed rules. Gemini only writes the few sentences above them, and the brief does without them
when it cannot. It holds no prices, so everyone may have it.
"""

import json
from datetime import date, datetime, time, timedelta

from pydantic import AwareDatetime, BaseModel

from ..gemini import Gemini, NoAnswer, advises
from ..market.clock import IST, phases
from ..news.dates import Event
from ..news.dedupe import same_story
from ..news.models import NewsItem, Tone
from ..radar.news import weigh
from ..radar.rumours import Rumour, Status
from ..storage import Storage
from .ask import check_numbers

PARTS = {
    "morning": (time(8, 45), time(12, 0)),
    "evening": (time(16, 30), time(22, 0)),
}  # when it is due, and until when
SEND_WITHIN = timedelta(hours=2)
MOST = 8
AHEAD = timedelta(days=3)
NOTES = {
    Status.UNCONFIRMED: "Not confirmed.",
    Status.NO_ANSWER: "Not confirmed.",
    Status.CONFIRMED: "The company confirms this.",
    Status.DENIED: "The company denies this.",
    Status.CLARIFIED: "The company has answered this.",
}
CLAIMS = {"rumour": "Not confirmed.", "opinion": "An opinion."}
KEEP = 60  # of Gemini's requests a day
TASK = """Write two or three plain sentences that sum up this brief on Indian companies, only from the facts given. Start with \
what matters most. Call unconfirmed reports unconfirmed. Copy numbers exactly and never work out new ones."""
SCHEMA = {"type": "OBJECT", "properties": {"overview": {"type": "STRING"}}, "required": ["overview"]}


class Told(BaseModel):
    symbol: str
    title: str
    url: str | None
    label: str
    published_at: AwareDatetime
    tone: Tone
    impact: int | None  # None: Gemini has not read it
    reason: str
    note: str = ""  # whether it is confirmed


class Brief(BaseModel):
    part: str
    day: date
    at: AwareDatetime
    since: AwareDatetime
    overview: str = ""  # written by Gemini
    stories: list[Told]
    more: list[Told]  # the most important story of every other share
    rumours: list[Rumour]
    answered: list[Rumour]
    dates: list[Event]


def due(now: datetime) -> str | None:
    now = now.astimezone(IST)
    if not phases(now.date()):
        return None
    return next((part for part, (start, end) in PARTS.items() if start <= now.time() <= end), None)


def since(part: str, now: datetime) -> datetime:
    day = now.astimezone(IST).date()
    if part == "evening":
        return datetime.combine(day, PARTS["morning"][0], IST)
    day -= timedelta(days=1)
    while not phases(day):
        day -= timedelta(days=1)
    return datetime.combine(day, PARTS["evening"][0], IST)


def build(
    part: str, now: datetime, items: dict[str, list[NewsItem]], rumours: list[Rumour], events: list[Event]
) -> Brief:
    start, today = since(part, now), now.astimezone(IST).date()

    def rank(pair: tuple[str, NewsItem]) -> tuple:
        item, found = pair[1], weigh(pair[1])
        return (found.points if found else item.reading.impact if item.reading else 0, item.published_at)

    fresh = [
        (symbol, i) for symbol, own in items.items() for i in own
        if i.kind != "social" and not i.promo and start < i.published_at <= now
    ]  # fmt: skip
    distinct: list[tuple[str, NewsItem]] = []
    for symbol, item in sorted(fresh, key=rank, reverse=True):
        if not any(item.id == d.id or same_story(d.title, item.title) for _, d in distinct):
            distinct.append((symbol, item))
    notes = {(r.symbol, m.id): NOTES[r.status] for r in rumours for m in r.reports}
    told = [
        Told(
            note=notes.get((symbol, i.id)) or CLAIMS.get(i.reading.claim if i.reading else "", ""),
            symbol=symbol, title=i.title, url=i.url, label=i.label, published_at=i.published_at, tone=i.tone,
            impact=i.reading.impact if i.reading else None, reason=i.reading.reason if i.reading else "",
        )
        for symbol, i in distinct
    ]  # fmt: skip
    first, rest = told[:MOST], {}
    for story in told[MOST:]:
        if story.symbol not in {s.symbol for s in first}:
            rest.setdefault(story.symbol, story)
    from_day = today if part == "morning" else today + timedelta(days=1)
    return Brief(
        part=part, day=today, at=now, since=start, stories=first, more=list(rest.values()),
        rumours=[r for r in rumours if r.status is Status.UNCONFIRMED and r.started_at > start],
        answered=[r for r in rumours if r.answer and r.changed_at > start],
        dates=[e for e in events if from_day <= e.day <= today + AHEAD],
    )  # fmt: skip


async def write_overview(gemini: Gemini, brief: Brief) -> str:
    """Empty when Gemini cannot be asked, or when what it wrote fails a check."""
    facts = json.dumps(
        {
            "stories": [f"{s.symbol}: {s.title}. {s.note} {s.reason}" for s in brief.stories],
            "unconfirmed reports": [r.reports[0].title for r in brief.rumours],
            "answered reports": [f"{r.reports[0].title}: {r.status}" for r in brief.answered],
            "coming up": [f"{e.symbol}: {e.title} on {e.day:%d %B %Y}" for e in brief.dates],
        },
        ensure_ascii=False,
    )
    if not (brief.stories or brief.rumours or brief.dates):
        return ""
    try:
        answer = await gemini.ask(TASK, facts, SCHEMA, keep=KEEP)
    except NoAnswer:
        return ""
    said = " ".join(str(answer.get("overview") or "").split())[:700] if isinstance(answer, dict) else ""
    return "" if advises(said) or "fraud" in said.lower() or check_numbers(said, facts)[1] else said


def clock(at: datetime) -> str:
    at = at.astimezone(IST)
    return f"{at.day} {at:%B}, {at.hour % 12 or 12}:{at:%M} {'am' if at.hour < 12 else 'pm'}"


def text(brief: Brief, watchlist: list[str], names: dict[str, str], site: str | None) -> str:
    """The brief as a message. The reader's own shares come first."""

    def line(s: Told) -> str:
        note = f" {s.note}" if s.note else ""
        return f"• {names.get(s.symbol, s.symbol)}: {s.title} ({s.label}, {clock(s.published_at)}){note}"

    own = [s for s in (*brief.stories, *brief.more) if s.symbol in watchlist]
    others = [s for s in brief.stories if s.symbol not in watchlist]
    listed = {s.title for s in (*own[:MOST], *others)}
    waiting = [r for r in brief.rumours if r.reports[0].title not in listed]
    parts = [
        ("Your shares", [line(s) for s in own[:MOST]]),
        ("Everything else" if own else "News and filings", [line(s) for s in others]),
        (
            "Unconfirmed reports",
            [f"• {names.get(r.symbol, r.symbol)}: {r.reports[0].title}" for r in waiting[:5]],
        ),
        (
            "Answered by the company",
            [f"• {names.get(r.symbol, r.symbol)}: {r.answer.title}" for r in brief.answered[:5]],
        ),
        (
            "Coming up",
            [f"• {e.day.day} {e.day:%B}: {names.get(e.symbol, e.symbol)}, {e.title}" for e in brief.dates[:10]],
        ),
    ]
    said = [f"{brief.part.capitalize()} brief, {clock(brief.at)}", *([brief.overview] if brief.overview else [])]
    said += ["\n".join([title, *lines]) for title, lines in parts if lines]
    if len(said) == 1:
        said.append("Nothing important came out since the last brief.")
    end = f"Not investment advice.{f' All of it: {site}/brief' if site else ''} You can turn briefs off on the Account page."
    body = "\n\n".join(said)
    return f"{body[: 3700 - len(end)]}\n\n{end}"


class BriefStore:
    def __init__(self, storage: Storage):
        self._pool, self._table = storage.pool, f"{storage.namespace}.briefs"

    async def has(self, day: date, part: str) -> bool:
        return bool(await self._pool.fetchval(f"SELECT 1 FROM {self._table} WHERE day = $1 AND part = $2", day, part))

    async def save(self, brief: Brief) -> None:
        await self._pool.execute(
            f"INSERT INTO {self._table} VALUES ($1, $2, $3, $4) ON CONFLICT DO NOTHING",
            brief.day, brief.part, brief.at, brief.model_dump_json(),
        )  # fmt: skip

    async def recent(self, most: int = 6) -> list[Brief]:
        rows = await self._pool.fetch(f"SELECT value FROM {self._table} ORDER BY at DESC LIMIT $1", most)
        return [Brief.model_validate_json(r["value"]) for r in rows]
