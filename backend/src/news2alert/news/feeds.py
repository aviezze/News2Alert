"""The feeds, and how to read them. Only headline, link and time are kept, never the article."""

import hashlib
import re
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import NamedTuple

import feedparser

from ..market.clock import IST
from ..market.universe import instruments
from .link import company
from .models import RawItem
from .text import plain, safe_link

KEEP = timedelta(days=7)
NAMES = {i.symbol: i.name for i in instruments()}


class FeedSpec(NamedTuple):
    name: str
    label: str
    url: str
    kind: str  # news | filing | official | dates
    every: int  # seconds between checks
    credibility: float  # 0 to 1, how much its tone counts
    only: str = ""  # keep only links that match
    market: bool = False  # items that name no tracked company still matter to the whole market


BS = "https://www.business-standard.com/rss/"
NSE_FILES = "https://nsearchives.nseindia.com/content/RSS/"

# Checked on 21 Dec 2026. NSE and SEBI state how often to check (5 and 60 minutes); that is respected.
SOURCES = (
    FeedSpec("bs-markets", "Business Standard", BS + "markets-106.rss", "news", 45, 0.9, market=True),
    FeedSpec("bs-companies", "Business Standard", BS + "companies-101.rss", "news", 45, 0.9),
    FeedSpec("bs-results", "Business Standard", BS + "companies/quarterly-results-10103.rss", "news", 180, 0.9),
    FeedSpec("bs-economy", "Business Standard", BS + "economy-102.rss", "news", 180, 0.9),
    FeedSpec(
        "nse",
        "NSE filing",
        NSE_FILES + "Online_announcements.xml",
        "filing",
        300,
        1.0,
    ),
    FeedSpec("rbi", "RBI", "https://www.rbi.org.in/pressreleases_rss.xml", "official", 300, 1.0),
    FeedSpec(
        "sebi", "SEBI", "https://www.sebi.gov.in/sebirss.xml", "official", 3600, 1.0, r"/(press-releases|circulars)/"
    ),
)


def extra_feeds(setting: str) -> list[FeedSpec]:
    """Reads EXTRA_FEEDS, written as: Name|https://address, Other name|https://other"""
    feeds = []
    for entry in filter(None, (part.strip() for part in setting.split(","))):
        label, _, url = (part.strip() for part in entry.partition("|"))
        if not label or safe_link(url) is None:
            raise ValueError(f"EXTRA_FEEDS entry {entry!r} must look like: Name|https://address")
        name = "extra-" + hashlib.sha256(url.encode()).hexdigest()[:8]
        feeds.append(FeedSpec(name, label[:40], url, "news", 120, 0.7))
    return feeds


def item_id(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:24]


def when(text: str, now: datetime) -> datetime:
    """Times without a zone are Indian time. A missing or impossible time becomes the time it was first seen."""
    text = " ".join(text.split())
    at = None
    for form in ("%d-%b-%Y %H:%M:%S", "%d %b, %Y %z", "%d %b, %Y", None):
        try:
            at = datetime.strptime(text, form) if form else parsedate_to_datetime(text)  # noqa: DTZ007 (zone added below)
            break
        except ValueError:
            continue
    if at is None:
        return now
    if at.tzinfo is None:
        at = at.replace(tzinfo=IST)
    return min(at, now)


def _filing(title: str, detail: str) -> tuple[str, str] | None:
    symbol = company(title)
    if symbol is None:
        return None
    text, _, subject = detail.partition("|SUBJECT:")
    text = re.sub(
        r"^.{3,120}? has informed the Exchange (?:about|regarding|that)?\s*(?:the )?", "", text, flags=re.IGNORECASE
    )
    text, subject = text.strip(" '\"."), subject.strip(" '\".")
    if subject and subject.lower() not in text.lower():
        text = f"{subject}. {text}" if text else subject
    return symbol, plain(f"{NAMES[symbol]}: {text or 'New filing'}")


def parse_feed(body: bytes, spec: FeedSpec, now: datetime) -> list[RawItem]:
    feed = feedparser.parse(body, sanitize_html=False, resolve_relative_uris=False)
    if not feed.get("version"):
        raise ValueError("the answer is not a news feed")
    items: dict[str, RawItem] = {}
    seen: set[tuple[str, str]] = set()
    for entry in feed.entries:
        title, detail = plain(entry.get("title")), plain(entry.get("summary"), 1000)
        link = entry.get("link") or ""
        url = safe_link(link)
        if not title or (spec.only and not re.search(spec.only, link)):
            continue
        at = when(entry.get("published", ""), now)
        if now - at > KEEP:
            continue
        symbols = None
        key = entry.get("id") or link or title
        if spec.kind == "filing":
            filing = _filing(title, detail)
            if filing is None:
                continue
            symbols, title = (filing[0],), filing[1]
            key = f"{title}\n{link}"
            if (title, link) in seen:  # the exchange repeats some entries a second apart
                continue
            seen.add((title, link))
        found = item_id(spec.name.split("-")[0], key)
        items[found] = RawItem(
            id=found,
            source=spec.name,
            kind=spec.kind,
            title=title,
            detail=detail,
            url=url,
            published_at=at,
            symbols=symbols,
            market=spec.market or spec.kind == "official",
        )
    return list(items.values())
