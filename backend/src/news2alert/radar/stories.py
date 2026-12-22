"""Alerts from the news alone. They use no prices, so every visitor may have them."""

from datetime import datetime, timedelta

from ..news.dedupe import same_story
from ..news.models import NewsItem
from ..storage import Storage
from .models import StoryAlert
from .news import causes, read_news, weigh
from .shocks import RANK, Severity

FRESH = timedelta(hours=3)
QUIET = timedelta(hours=6)  # after an alert, the same share rings again only for something worse
MOST_SHARES = 3  # a story that names more companies is about the market, not about one of them
BURST = 5  # points
NEXT = {Severity.LOW: Severity.MEDIUM, Severity.MEDIUM: Severity.HIGH, Severity.HIGH: Severity.CRITICAL,
        Severity.CRITICAL: Severity.CRITICAL}  # fmt: skip
COLUMNS = tuple(StoryAlert.model_fields)


def _level(points: float) -> Severity:
    return Severity.HIGH if points >= 14 else Severity.MEDIUM if points >= 10 else Severity.LOW


def waits(item: NewsItem, now: datetime, wait: timedelta) -> bool:
    """Whether Gemini gets a little longer to read a story before its wording decides."""
    return item.kind != "social" and not item.readings and now - item.seen_at < wait


def find_stories(
    symbol: str,
    items: list[NewsItem],
    now: datetime,
    usual_counts: list[int],
    known: list[StoryAlert],
    wait: timedelta = timedelta(0),
) -> list[StoryAlert]:
    """New alerts for one share. known: its alerts so far. wait: how long an unread story waits for Gemini."""
    signals = {s.kind: s for s in read_news(items, now, now - FRESH, usual_counts)}
    burst = signals.get("stories")
    busy = burst is not None and burst.points >= BURST
    around = tuple(signals[k].text for k in ("stories", "tone") if k in signals)
    seen, found = list(known), []

    def add(item: NewsItem, id: str, severity: Severity, direction: int, reasons: tuple[str, ...]) -> None:
        alert = StoryAlert(
            id=id, symbol=symbol, severity=severity, direction=direction, title=item.title, url=item.url,
            label=item.label, published_at=item.published_at, at=now, reasons=reasons,
        )  # fmt: skip
        seen.append(alert)
        found.append(alert)

    for item in sorted(items, key=lambda n: n.published_at):
        if item.kind == "social" or item.promo or not now - FRESH < item.published_at <= now:
            continue
        what = weigh(item)
        if what is None or len(item.symbols) > MOST_SHARES or waits(item, now, wait):
            continue
        id, severity = f"{symbol}:{item.id}", _level(what.points)
        if busy:
            severity = NEXT[severity]
        if any(
            s.id == id
            or same_story(s.title, item.title)
            or (now - s.at < QUIET and s.direction == what.direction and RANK[severity] <= RANK[s.severity])
            for s in seen
        ):
            continue
        add(item, id, severity, what.direction, (what.what, *around))

    if busy and not any(now - s.at < QUIET for s in seen):
        behind = causes(items, now, now - FRESH, most=1)
        if behind:
            tone = signals.get("tone")
            add(behind[0], f"{symbol}:burst:{now:%Y%m%d%H}", Severity.MEDIUM, tone.direction if tone else 0, around)
    return found


class StoryStore:
    def __init__(self, storage: Storage):
        self._pool, self._table = storage.pool, f"{storage.namespace}.stories"

    async def save(self, stories: list[StoryAlert]) -> None:
        await self._pool.executemany(
            f"""INSERT INTO {self._table} ({", ".join(COLUMNS)})
                VALUES ({", ".join(f"${n + 1}" for n in range(len(COLUMNS)))}) ON CONFLICT DO NOTHING""",
            [tuple(list(v) if isinstance(v := getattr(s, c), tuple) else v for c in COLUMNS) for s in stories],
        )

    async def recent(self, since: datetime, symbol: str | None = None, limit: int = 300) -> list[StoryAlert]:
        rows = await self._pool.fetch(
            f"""SELECT * FROM {self._table} WHERE at >= $1 AND ($2::text IS NULL OR symbol = $2)
                ORDER BY published_at DESC, id LIMIT $3""",
            since,
            symbol,
            limit,
        )
        return [StoryAlert(**row) for row in rows]
