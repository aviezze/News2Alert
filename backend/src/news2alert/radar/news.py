"""What the news adds to a sudden move, and which headlines go with it."""

import re
from datetime import datetime, timedelta
from functools import lru_cache
from typing import NamedTuple

from ..news.dedupe import same_story
from ..news.models import EVENTS, SIGN, NewsItem
from .price import Signal, _share

HOUR = timedelta(hours=1)
BY_IMPACT = {2: 11, 3: 15}  # points
PAST_DAYS = 4  # fewer days than this say nothing about what is usual


class Important(NamedTuple):
    points: float
    direction: int
    what: str = "Important news."


ROUTINE = re.compile(r"trading window|prohibition of insider trading|\bdenie[sd]\b|clarif", re.IGNORECASE)
CHIEFS = r"\b(?:ceo|cfo|md|chairman|managing director|chief executive|auditor)s?\b"
FELL = r"\b(?:falls?|fell|drops?|declin\w+|slips?|plung\w+|slump\w*|sinks?|tumbl\w+)"
IMPORTANT = [
    (re.compile(pattern, re.IGNORECASE), Important(points, direction, what))
    for pattern, points, direction, what in (
        (
            r"\bfraud\b|\bscam\b|forensic audit|embezzl|money laundering",
            15,
            -1,
            "A serious allegation about money is in the news.",
        ),
        (
            r"\b(?:cbi|ed|income tax|i-t|tax officials)\b.{0,30}\b(?:raids?|search\w*|arrests?)\b|\braids?\b.{0,40}\boffices?",
            15,
            -1,
            "A raid, search or arrest is in the news.",
        ),
        (
            r"\bsebi\b.{0,25}\b(?:orders?|bars?|bans?|penal\w+|fines?|show.cause|notice)\b",
            14,
            -1,
            "SEBI has taken or may take action.",
        ),
        (r"\bdefault(?:s|ed)?\b|insolven|bankrupt", 15, -1, "A default or insolvency is in the news."),
        (
            CHIEFS + r".{0,40}\b(?:resign\w*|quits?|steps? down)",
            13,
            -1,
            "A senior person is leaving.",
        ),
        (
            r"resignation of (?:the )?(?:ceo|cfo|md|managing director|chief|auditor)",
            13,
            -1,
            "A senior person is leaving.",
        ),
        (
            r"\busfda\b.{0,40}\b(?:warning|import alert|observations?|form 483)|(?:warning letter|import alert).{0,30}\busfda",
            12,
            -1,
            "The US drug regulator has raised a problem.",
        ),
        (r"\bdowngrad\w+", 10, -1, "An analyst has cut the rating."),
        (
            r"\bupgrad\w+\b.{0,40}\b(?:to|buy|outperform|overweight)\b|\bupgrades\b",
            10,
            1,
            "An analyst has raised the rating.",
        ),
        (
            r"\b(?:miss\w*|below)\b.{0,20}\b(?:estimates?|expectations?|forecasts?|street)",
            12,
            -1,
            "Results are below what was expected.",
        ),
        (r"\b(?:profit|revenue|earnings) (?:miss|shortfall)\b", 12, -1, "Results are below what was expected."),
        (
            r"\b(?:beat\w*|above|tops?)\b.{0,20}\b(?:estimates?|expectations?|forecasts?|street)",
            12,
            1,
            "Results are above what was expected.",
        ),
        (
            r"\b(?:profit|revenue|pat|earnings)\b.{0,25}\b(?:falls?|fell|drops?|declin\w+|slips?|plung\w+|slump\w*|sinks?|tumbl\w+)",
            11,
            -1,
            "Profit or sales have fallen.",
        ),
        (
            r"\b(?:profit|revenue|pat|earnings)\b.{0,25}\b(?:jumps?|surg\w+|soars?|doubles?|zooms?)",
            10,
            1,
            "Profit or sales have jumped.",
        ),
        (
            r"\b(?:cuts?|lowers?|slash\w*)\b.{0,25}\b(?:guidance|outlook|forecast)",
            12,
            -1,
            "The company expects less than before.",
        ),
        (
            r"\b(?:raises?|hikes?|lifts?)\b.{0,25}\b(?:guidance|outlook|forecast)",
            10,
            1,
            "The company expects more than before.",
        ),
        (
            r"\b(?:block|bulk) deals?\b|\bstake sale\b|\boffloads?\b|\bpledg\w+",
            9,
            0,
            "A large block of shares has changed or may change hands.",
        ),
        (
            r"\b(?:merger|demerger|acquires?|acquisition|buyback|bonus issue|stock split)\b",
            7,
            0,
            "A deal or a change to its shares is in the news.",
        ),
    )
]


@lru_cache(maxsize=10_000)
def important(title: str) -> Important | None:
    if ROUTINE.search(title):
        return None
    return max((found for pattern, found in IMPORTANT if pattern.search(title)), default=None, key=lambda f: f.points)


def weigh(n: NewsItem) -> Important | None:
    """How much a story matters: by its impact rating, or by its wording while Gemini has not read it."""
    if n.reading is None:
        return important(n.title)
    if n.reading.impact not in BY_IMPACT:
        return None
    what = n.reading.reason or f"{EVENTS[n.reading.event]}."
    what = f"Unconfirmed report. {what}" if n.reading.claim == "rumour" else what
    return Important(BY_IMPACT[n.reading.impact], SIGN.get(n.reading.tone, 0), what)


def _heard(items: list[NewsItem], now: datetime, since: datetime) -> list[NewsItem]:
    """Newest first: fair items published between `since` and `now`, each story once."""
    distinct: list[NewsItem] = []
    for n in sorted(items, key=lambda n: n.published_at, reverse=True):
        if n.promo or not since < n.published_at <= now:
            continue
        if n.kind == "news" and any(d.kind == "news" and same_story(d.title, n.title) for d in distinct):
            continue
        distinct.append(n)
    return distinct


def read_news(items: list[NewsItem], now: datetime, last_close: datetime, usual_counts: list[int]) -> list[Signal]:
    """usual_counts: stories in this same hour on each of the past days, at most seven."""
    signals = []
    heard = _heard(items, now, last_close)
    key = max(
        ((found, n) for n in heard if n.kind != "social" and (found := weigh(n))),
        default=None,
        key=lambda pair: pair[0].points,
    )
    if key:
        signals.append(Signal("headline", key[0].points, f"In the news: “{key[1].title}”", key[0].direction))

    recent = [n for n in heard if n.published_at > now - HOUR]
    if len(usual_counts) >= PAST_DAYS and len(recent) >= 3:
        usual = sum(usual_counts) / len(usual_counts)
        unusual = (len(recent) - usual) / max(usual, 0.5) ** 0.5
        if points := 10 * _share(unusual, 2, 6):
            expected = "none" if usual < 0.5 else f"about {usual:.0f}"
            signals.append(
                Signal("stories", points, f"{len(recent)} stories and posts in the last hour. Usually {expected}.")
            )

    before = [n for n in items if not n.promo and now - timedelta(hours=24) < n.published_at <= now - HOUR]
    if len(recent) >= 2 and len(before) >= 2:
        swing = sum(n.score for n in recent) / len(recent) - sum(n.score for n in before) / len(before)
        if points := 10 * _share(abs(swing), 0.6, 1.4):
            word = "better" if swing > 0 else "worse"
            signals.append(
                Signal("tone", points, f"News in the last hour reads much {word} than before.", 1 if swing > 0 else -1)
            )
    return signals


def causes(items: list[NewsItem], now: datetime, last_close: datetime, most: int = 5) -> list[NewsItem]:
    """The headlines most likely to be behind a move. The link is a guess from timing and wording, not proof."""

    def telling(n: NewsItem) -> tuple:
        found = weigh(n)
        return (found.points if found else 0, n.kind != "social", abs(n.score), n.published_at)

    return sorted(_heard(items, now, last_close), key=telling, reverse=True)[:most]
