"""Watches for activity that looks out of the ordinary. It never says why, because that cannot be known from here."""

import re
from datetime import datetime, timedelta
from typing import NamedTuple

from rapidfuzz import fuzz

from ..news.models import NewsItem
from .price import Reading, _share

DAY = timedelta(hours=24)
NEW_ACCOUNT = 30  # days
ALIKE = 88


class Activity(NamedTuple):
    score: int  # 0 to 100
    reasons: tuple[str, ...]
    posts: int


def _copies(posts: list[NewsItem]) -> int:
    """The most accounts that posted nearly the same text."""
    texts = [(re.sub(r"https?://\S+|[^\w\s]", " ", p.title.lower()).strip(), p.author) for p in posts]
    texts = [(t, a) for t, a in texts if len(t) >= 12][:200]
    return max((len({b for u, b in texts if fuzz.ratio(t, u) >= ALIKE}) for t, _ in texts), default=0)


def look(items: list[NewsItem], price: Reading, now: datetime, pattern: float | None) -> Activity:
    """pattern: how rare the recent price and volume pattern is, from 0 to 1, or None when no model is ready."""
    recent = [n for n in items if now - DAY < n.published_at <= now]
    posts = [n for n in recent if n.kind == "social"]
    parts: list[tuple[float, str]] = []

    copies = _copies(posts)
    if points := 30 * _share(copies, 2, 7):
        parts.append((points, f"{copies} accounts posted nearly the same text."))

    known = [p for p in posts if p.author_days is not None]
    fresh = {p.author for p in known if p.author_days < NEW_ACCOUNT}
    if len(known) >= 5 and (points := 20 * _share(len(fresh) / len({p.author for p in known}), 0.25, 0.75)):
        parts.append((points, f"{len(fresh)} of {len({p.author for p in known})} accounts are less than a month old."))

    promoters = {p.author for p in posts if p.promo}
    if promoters:
        points = 25 * _share(len(promoters), 0, 5)
        accounts = "1 account uses" if len(promoters) == 1 else f"{len(promoters)} accounts use"
        parts.append((points, f"{accounts} promotional wording, such as sure profits or invitations to a group."))

    heavy = any(s.kind == "volume" for s in price.signals)
    if price.points >= 25 and heavy and not any(n.kind != "social" for n in recent):
        parts.append((25, "The price and trading jumped, and we found no company news or filing in the last day."))

    if pattern is not None and (points := 20 * _share(pattern, 0.985, 0.999)):
        parts.append((points, "The mix of price and trading is one that rarely occurs."))

    parts.sort(key=lambda part: -part[0])
    return Activity(min(100, round(sum(p for p, _ in parts))), tuple(text for _, text in parts), len(posts))
