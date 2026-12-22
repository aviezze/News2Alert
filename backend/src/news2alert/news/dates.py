"""Results days, board meetings, dividends, bonuses and splits, as companies filed them. No date is ever worked out or guessed.

NSE lists board meetings and corporate actions in feeds of their own, each with its date. The text of an announcement adds
the ones that were filed while the app was not running.
"""

import re
from datetime import date, datetime, timedelta

import feedparser
from pydantic import AwareDatetime, BaseModel

from ..storage import Storage
from .feeds import NSE_FILES, FeedSpec, when
from .link import company
from .models import NewsItem
from .text import plain, safe_link

DATE_FEEDS = (
    FeedSpec("nse-meetings", "NSE board meetings", NSE_FILES + "Board_Meetings.xml", "dates", 600, 1.0),
    FeedSpec(
        "nse-actions", "NSE dividends, bonuses and splits", NSE_FILES + "Corporate_action.xml", "dates", 3600, 1.0
    ),
)
FAR = timedelta(days=200)
PLAIN = "Board meeting"


class Event(BaseModel):
    symbol: str
    kind: str  # results | meeting | dividend | bonus | split | buyback | rights | agm | other
    day: date
    title: str
    url: str | None
    filed_at: AwareDatetime
    moved: bool = False  # it takes the place of an earlier date


MONTHS = {m: n for n, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
DAY = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[\s\-/.,]+{MONTH}[\s\-/.,]+(\d{{4}})\b|\b{MONTH}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b"
    r"|\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})\b",
    re.IGNORECASE,
)
PERIOD = re.compile(r"\b(?:ended|ending|quarter|year|period)\W*(?:on\W*)?$", re.IGNORECASE)
RESULTS = re.compile(r"\bfinancial results?\b", re.IGNORECASE)
MOVED = re.compile(r"\bre-?scheduled\b|\bpostponed\b|\bpreponed\b|\brevised\b", re.IGNORECASE)
KINDS = [
    (kind, about, re.compile(pattern, re.IGNORECASE))
    for kind, about, pattern in (
        ("dividend", "a dividend", r"\bdividend"),
        ("bonus", "a bonus issue", r"\bbonus\b"),
        ("split", "a share split", r"\bsplit\b|\bsub-?division\b"),
        ("buyback", "a buyback", r"\bbuy[\s-]?back"),
        ("rights", "a rights issue", r"\brights\b"),
        ("meeting", "raising funds", r"\bfund[\s-]?raising\b|\braising (?:of )?funds\b"),
    )
]


def _day(m: re.Match[str]) -> date | None:
    d1, m1, y1, m2, d2, y2, d3, m3, y3 = m.groups()
    try:
        if d1:
            return date(int(y1), MONTHS[m1.lower()], int(d1))
        if d2:
            return date(int(y2), MONTHS[m2.lower()], int(d2))
        return date(int(y3), int(m3), int(d3))  # day first, as in India
    except ValueError:
        return None


def _first_day(text: str, filed: date) -> date | None:
    for m in DAY.finditer(text[:220]):
        day = _day(m)
        if day and not PERIOD.search(text[: m.start()]) and filed <= day <= filed + FAR:
            return day
    return None


def _meeting(text: str) -> tuple[str, str]:
    """What a board meets about: results have a kind of their own."""
    if RESULTS.search(text):
        return "results", "Results"
    about = next((about for _, about, pattern in KINDS if pattern.search(text)), None)
    return "meeting", f"Board meets on {about}" if about else PLAIN


def _readable(link: str | None) -> str | None:
    """Every filing comes a second time as a file for computers, which tells a person nothing."""
    link = safe_link(link)
    return None if link is None or link.lower().endswith(".xml") else link


def _tidy_purpose(text: str) -> str:
    text = re.sub(r"\s-\s", ", ", text.replace("/-", "")).lower().replace("rs ", "Rs ")
    return text[:1].upper() + text[1:]


def parse_dates(body: bytes, now: datetime) -> list[Event]:
    """Reads both feeds. Each entry names its date itself."""
    feed = feedparser.parse(body, sanitize_html=False, resolve_relative_uris=False)
    if not feed.get("version"):
        raise ValueError("the answer is not a news feed")
    found = []
    for entry in feed.entries:
        title, text = plain(entry.get("title")), plain(entry.get("summary"), 1000)
        filed = when(entry.get("published", ""), now)
        name, _, ex_day = title.partition(" - Ex-Date:")
        symbol = company(name)
        if symbol is None:
            continue
        about, _, meets = text.partition("|Meeting Date:")
        day = _first_day(ex_day or meets, filed.date() - timedelta(days=30))
        if day is None:
            continue
        if ex_day:
            purpose = next((p[8:].strip() for p in text.split("|") if p.startswith("PURPOSE:")), "")
            kind = next((kind for kind, _, pattern in KINDS if pattern.search(purpose)), "other")
            title, url = _tidy_purpose(purpose) or "Corporate action", None  # its link only opens a general page
        else:
            (kind, title), url = _meeting(about), _readable(entry.get("link"))
        moved = bool(MOVED.search(about))
        found.append(Event(symbol=symbol, kind=kind, day=day, title=title, url=url, filed_at=filed, moved=moved))
    return found


def from_filing(item: NewsItem) -> list[Event]:
    """The date in an announcement, when the words right before it say what happens on it."""
    text = item.title.partition(": ")[2]
    if re.search(r"\boutcome\b", text, re.IGNORECASE):
        return []
    for pattern in (
        r"\bmeeting to be held on\b",
        r"\bboard meeting\b.{0,30}\bheld on\b",
        r"\brecord date for the purpose of\b",
    ):
        if not (m := re.search(pattern, text, re.IGNORECASE)):
            continue
        day = _first_day(text[m.end() :], item.published_at.date())
        if day is None:
            return []
        if "record date" in pattern:
            kind, about = next(((kind, about) for kind, about, p in KINDS if p.search(text)), ("other", ""))
            title = f"Record date for {about}" if about else "Record date"
        elif re.search(r"\bannual general meeting\b", text, re.IGNORECASE):
            kind, title = "agm", "Annual general meeting"
        elif re.search(r"\bboard meeting\b|\bmeeting of the board\b", text, re.IGNORECASE):
            kind, title = _meeting(text)
        else:
            return []
        url, moved = _readable(item.url), bool(MOVED.search(text))
        return [
            Event(symbol=s, kind=kind, day=day, title=title, url=url, filed_at=item.published_at, moved=moved)
            for s in item.symbols
        ]
    return []


def tidy(events: list[Event]) -> list[Event]:
    """A meeting is filed twice, once without its purpose. The one that says more stays."""
    said = {(e.symbol, e.day) for e in events if e.title != PLAIN}
    return [e for e in events if e.title != PLAIN or (e.symbol, e.day) not in said]


class EventStore:
    def __init__(self, storage: Storage):
        self._pool, self._table = storage.pool, f"{storage.namespace}.events"

    async def save(self, events: list[Event]) -> None:
        async with self._pool.acquire() as conn, conn.transaction():
            for e in sorted(events, key=lambda e: e.filed_at):
                if e.moved:
                    await conn.execute(
                        f"""DELETE FROM {self._table} WHERE symbol = $1 AND kind = ANY($2) AND day <> $3 AND day >= $4
                            AND filed_at < $5""",
                        e.symbol,
                        ["results", "meeting"] if e.kind in ("results", "meeting") else [e.kind],
                        e.day,
                        e.filed_at.date(),
                        e.filed_at,
                    )
                await conn.execute(
                    f"""INSERT INTO {self._table} AS t VALUES ($1, $2, $3, $4, $5, $6)
                        ON CONFLICT (symbol, kind, day) DO UPDATE SET url = coalesce(EXCLUDED.url, t.url),
                        title = CASE WHEN EXCLUDED.title = $7 THEN t.title ELSE EXCLUDED.title END""",
                    e.symbol,
                    e.kind,
                    e.day,
                    e.title,
                    e.url,
                    e.filed_at,
                    PLAIN,
                )

    async def between(self, first: date, last: date, symbol: str | None = None) -> list[Event]:
        rows = await self._pool.fetch(
            f"""SELECT * FROM {self._table} WHERE day BETWEEN $1 AND $2 AND ($3::text IS NULL OR symbol = $3)
                ORDER BY day, symbol, kind""",
            first,
            last,
            symbol,
        )
        return tidy([Event(**row) for row in rows])
