"""Did prices move after news or posts? Rank correlations between tone, number of stories and what came next.

And who had a story first: how long each source took after the first one, by the times that the sources give themselves.
"""

import bisect
import math
import statistics
from datetime import datetime, timedelta

from pydantic import AwareDatetime, BaseModel

from ..news.dedupe import same_story
from ..news.models import NewsItem
from ..radar.rumours import topic_of

LAGS = {"15 minutes": 1, "1 hour": 4, "1 day": 25, "3 days": 75}  # in trading quarter-hours
ENOUGH = 20
ONE_STORY = timedelta(hours=12)
TOO_LATE = timedelta(hours=6)  # what reached the app this long after it came out says nothing about speed
QUARTER = timedelta(minutes=15)


class LabRow(BaseModel):
    lag: str
    cases: int
    tone: float | None  # -1 to 1: tone against the move that followed
    tone_chance: float | None  # p-value
    count: float | None  # number of stories against the size of the move
    count_chance: float | None


def cases(items: list[NewsItem], bars: list[tuple]) -> dict[str, list[tuple[float, int, float]]]:
    """(tone, stories, move after) for each quarter-hour with news. The move starts at the first price after the story."""
    starts: list[datetime] = [ts for ts, opened, close, _ in bars if opened and close]
    prices = [(opened, close) for _, opened, close, _ in bars if opened and close]
    found: dict[int, list[float]] = {}
    for item in items:
        if not item.promo:
            found.setdefault(bisect.bisect_left(starts, item.published_at), []).append(item.score)
    return {
        lag: [
            (sum(scores) / len(scores), len(scores), 100 * (prices[at + ahead - 1][1] / prices[at][0] - 1))
            for at, scores in found.items()
            if at + ahead - 1 < len(prices)
        ]
        for lag, ahead in LAGS.items()
    }


def _rank(xs: list[float], ys: list[float]) -> tuple[float | None, float | None]:
    if len(xs) < ENOUGH or len(set(xs)) < 2 or len(set(ys)) < 2:
        return None, None
    from scipy.stats import spearmanr

    r, p = spearmanr(xs, ys)
    return (None, None) if math.isnan(r) else (round(float(r), 3), round(float(p), 3))


def table(shares: list[dict[str, list[tuple[float, int, float]]]]) -> list[LabRow]:
    rows = []
    for lag in LAGS:
        all_ = [c for share in shares for c in share[lag]]
        tone, tone_chance = _rank([c[0] for c in all_], [c[2] for c in all_])
        count, count_chance = _rank([c[1] for c in all_], [abs(c[2]) for c in all_])
        rows.append(
            LabRow(
                lag=lag,
                cases=len(all_),
                tone=tone,
                tone_chance=tone_chance,
                count=count,
                count_chance=count_chance,
            )
        )
    return rows


class Sighting(BaseModel):
    label: str
    title: str
    url: str | None
    at: AwareDatetime
    minutes: float = 0  # after the first


class Moves(BaseModel):
    """Changes in percent, from the prices of each quarter-hour."""

    before: float | None  # in the half hour up to the first report
    quarter: float | None
    hour: float | None


class LabStory(BaseModel):
    symbol: str
    topic: str
    sources: list[Sighting]
    moves: Moves | None


class LabSource(BaseModel):
    label: str
    stories: int
    first: int
    behind: float  # minutes, the middle one of its delays


class FirstReports(BaseModel):
    stories: list[LabStory]
    sources: list[LabSource]


def _moves(bars: list[tuple], at: datetime) -> Moves | None:
    """None without a price from that very time. Nothing is filled in between."""
    ends = [ts + QUARTER for ts, _, close, _ in bars if close]
    closes = [close for _, _, close, _ in bars if close]

    def price(when: datetime) -> float | None:
        n = bisect.bisect_right(ends, when) - 1
        return closes[n] if n >= 0 and when - ends[n] < QUARTER else None

    def change(old: float | None, new: float | None) -> float | None:
        return round(100 * (new / old - 1), 2) if old and new else None

    if (then := price(at)) is None:
        return None
    before, quarter, hour = (price(at + timedelta(minutes=m)) for m in (-30, 15, 60))
    return Moves(before=change(before, then), quarter=change(then, quarter), hour=change(then, hour))


def _sightings(item: NewsItem) -> list[Sighting]:
    own = Sighting(label=item.label, title=item.title, url=item.url, at=item.published_at)
    others = [
        own.model_copy(update={"label": label, "at": at, "url": None})
        for label, at in zip(item.also, item.also_at, strict=False)
    ]
    return [own, *others]


def first_reports(news: dict[str, list[NewsItem]], bars: dict[str, list[tuple]], most: int = 40) -> FirstReports:
    """Stories that at least two sources carried: the same subject about one share within twelve hours, or one headline."""
    stories = []
    for symbol, items in news.items():
        groups: list[tuple[str, list[NewsItem]]] = []
        for item in sorted(items, key=lambda i: i.published_at):
            topic = topic_of(item)
            if item.promo or item.seen_at - item.published_at > TOO_LATE or not (topic or item.also_at):
                continue
            for name, group in groups:
                near = item.published_at - group[0].published_at <= ONE_STORY
                if near and (name == topic or same_story(group[0].title, item.title)):
                    group.append(item)
                    break
            else:
                groups.append((topic or "News", [item]))
        for topic, group in groups:
            seen: dict[str, Sighting] = {}
            for s in sorted((s for i in group for s in _sightings(i)), key=lambda s: s.at):
                seen.setdefault(s.label, s)
            if len(seen) < 2:
                continue
            first = next(iter(seen.values())).at
            told = [
                s.model_copy(update={"minutes": round((s.at - first).total_seconds() / 60, 1)}) for s in seen.values()
            ]
            stories.append(
                LabStory(symbol=symbol, topic=topic, sources=told, moves=_moves(bars.get(symbol, []), first))
            )
    delays: dict[str, list[float]] = {}
    for story in stories:
        for s in story.sources:
            delays.setdefault(s.label, []).append(s.minutes)
    sources = [
        LabSource(label=label, stories=len(d), first=sum(m < 1 for m in d), behind=round(statistics.median(d), 1))
        for label, d in delays.items()
    ]
    stories.sort(key=lambda s: s.sources[0].at, reverse=True)
    return FirstReports(stories=stories[:most], sources=sorted(sources, key=lambda s: (-s.stories, s.behind)))
